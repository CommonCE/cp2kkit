"""Native-grid electrostatic potential conversion and density-isosurface analysis."""
import csv
import itertools
import math
from array import array
from contextlib import ExitStack

from . import __version__
from .cube import (BOHR_TO_ANGSTROM, HARTREE_TO_EV, HARTREE_TO_KCAL_MOL,
                   POTENTIAL_REFERENCE_WARNING, POTENTIAL_UNITS, CubeReader, Statistics, Sum,
                   _write_header, angstrom_grid, artifact_metadata, compare_cube_grids,
                   cross_product, finite, finite_parameter, grid_position, plane_geometry,
                   staged_cube_artifacts, write_scalar)
from .errors import KitError, ParseError
from .io import json_text
from .models import SCHEMA_VERSION
from .structure import ELEMENT_ORDER

MAX_SURFACE_TRIANGLES = 2_000_000
SURFACE_HIST_BINS = 4096
PLANAR_COLUMNS = ("index", "distance_angstrom", "mean_potential", "min_potential",
                  "max_potential", "std_potential", "unit")
INPUT_CONVENTIONS = ("auto", "cp2k-v-hartree", "physical-esp")
UNIT_SCALE = (1.0, HARTREE_TO_EV, HARTREE_TO_KCAL_MOL)
UNIT_ALIASES = {"au": 0, "hartree": 0, "hartree/e": 0, "ev": 1, "v": 1, "ev/e": 1,
                "kcal/mol": 2, "kcal/(mol*e)": 2}
# Binary corner index: X=4, Y=2, Z=1. All six tetrahedra share the body diagonal.
KUHN_TETRAHEDRA = tuple((0, a, a+b, 7) for a, b, _ in itertools.permutations((4, 2, 1)))


class _Moments:
    """Population moments of streamed voxel or plane values."""
    def __init__(self):
        self.count = 0
        self.mean = 0.0
        self.minimum = self.maximum = None
        self.m2 = Sum()

    def add(self, value):
        if not self.count:
            self.minimum = self.maximum = self.mean = value
        else:
            self.minimum, self.maximum = min(self.minimum, value), max(self.maximum, value)
            delta = value-self.mean
            self.mean = finite(self.mean+delta/(self.count+1), "potential mean")
            self.m2.add(finite((delta*(self.count/(self.count+1)))*delta, "potential central moment"))
        self.count += 1

    def report(self, unit):
        return {"minimum": self.minimum, "maximum": self.maximum, "mean": self.mean,
                "std": math.sqrt(self.m2.value()/self.count), "value_count": self.count, "unit": unit}


def _unit_index(unit):
    if not isinstance(unit, str) or unit.strip().lower() not in UNIT_ALIASES:
        raise KitError(f"Unsupported ESP unit: {unit}")
    return UNIT_ALIASES[unit.strip().lower()]


def _conversion(cube, requested, output, esp_unit):
    metadata = cube.potential_convention
    if metadata is None:
        if requested == "auto":
            raise KitError("Untagged potential CUBE: specify potential_convention explicitly")
        expected = {"cp2k-v-hartree": "hartree-potential", "physical-esp": "physical-esp"}[requested]
        if cube.scalar_type not in ("unknown", expected):
            raise KitError("Explicit potential convention conflicts with CUBE scalar type")
        convention = requested
        input_sign = -1 if requested == "cp2k-v-hartree" else 1
    else:
        convention = metadata["convention"]
        if requested != "auto" and requested != convention:
            raise KitError("Explicit potential convention conflicts with recognized CUBE provenance")
        input_sign = metadata["physical_esp_sign_factor"]
    input_index = 0 if cube.scalar_unit == "unknown" else _unit_index(cube.scalar_unit)
    output_index = 0 if esp_unit is None else _unit_index(esp_unit)
    input_unit = ("hartree/e", "eV/e", "kcal/(mol*e)")[input_index]
    if convention == "electron-potential":
        input_unit = POTENTIAL_UNITS[convention][input_index]
    return (convention, input_unit, POTENTIAL_UNITS[output][output_index],
            input_sign*(1 if output == "physical-esp" else -1), UNIT_SCALE[output_index]/UNIT_SCALE[input_index])


def _write_planes(artifact, planes, geometry, unit):
    writer = csv.writer(artifact[2], lineterminator="\n")
    writer.writerow(PLANAR_COLUMNS)
    for index, plane in enumerate(planes):
        distance = finite(geometry["origin_projection_angstrom"]+index*geometry["plane_spacing_angstrom"], "plane position")
        writer.writerow([index, *(format(v, ".17g") for v in (distance, plane.mean, plane.minimum,
                         plane.maximum, math.sqrt(plane.m2.value()/plane.count))), unit])
    return artifact_metadata(artifact, columns=list(PLANAR_COLUMNS), unit=unit, **geometry,
                             min_plane_mean=min(p.mean for p in planes), max_plane_mean=max(p.mean for p in planes))


def _intersect(inside, outside, density, vertices, iso):
    high, low = density[inside], density[outside]
    span = high - low
    if math.isfinite(span):
        w_inside = (iso - low) / span
        w_outside = (high - iso) / span
    else:
        half_span = high / 2 - low / 2
        w_inside = (iso / 2 - low / 2) / half_span
        w_outside = (high / 2 - iso / 2) / half_span
    # Each vertex carries XYZ in angstrom followed by converted ESP.
    return tuple(a if a == b else finite(w_inside * a + w_outside * b, "isosurface interpolation")
                 for a, b in zip(vertices[inside], vertices[outside]))


def _cell_triangles(density, vertices, iso):
    seen_exact = set()
    for tet in KUHN_TETRAHEDRA:
        inside = [i for i in tet if density[i] >= iso]
        outside = [i for i in tet if density[i] < iso]
        if not inside or not outside:
            continue
        if len(inside) == 1 or len(outside) == 1:
            face = None
            if len(inside) == 3 and all(density[i] == iso for i in inside):
                exact_key = tuple(sorted(inside))
                if exact_key in seen_exact:
                    continue
                seen_exact.add(exact_key)
                for mask in (4, 2, 1):
                    side = inside[0] & mask
                    if all((i & mask) == side for i in inside):
                        face = mask, side, inside
                        break
            yield tuple(_intersect(i, j, density, vertices, iso) for i in inside for j in outside), face
        else:
            a, b, c, d = (_intersect(i, j, density, vertices, iso) for i in inside for j in outside)
            yield (a, b, d), None
            yield (a, d, c), None


def _surface_triangles(potential, density, cube, iso):
    """Yield triangle area, mean ESP and 3 vertices using only two X slabs."""
    nx, ny, nz = cube.shape
    origin, vectors = angstrom_grid(cube)
    local_corners = [grid_position((0.0, 0.0, 0.0), vectors, i >> 2, (i >> 1) & 1, i & 1)
                     for i in range(8)]
    nyz = ny*nz

    def slab(stream):
        return array("d", itertools.islice(stream, nyz))

    prev_p, prev_d = slab(potential), slab(density)
    offsets = (0, 1, nz, nz+1)
    triangle_count = 0
    prev_x_faces = set()
    for x in range(nx-1):
        curr_x_faces, curr_yz_faces = set(), set()
        next_p, next_d = slab(potential), slab(density)
        for y in range(ny-1):
            for z in range(nz-1):
                base = y*nz+z
                indices = [base+o for o in offsets]
                ds = [s[i] for s in (prev_d, next_d) for i in indices]
                if not min(ds) < iso <= max(ds):
                    continue
                ps = [s[i] for s in (prev_p, next_p) for i in indices]
                local_vertices = [(*local_corners[i], p) for i, p in enumerate(ps)]
                cell_origin = None
                for triangle, face in _cell_triangles(ds, local_vertices, iso):
                    a, b, c = triangle
                    u = tuple(b[i]-a[i] for i in range(3))
                    v = tuple(c[i]-a[i] for i in range(3))
                    area = finite(0.5*math.hypot(*cross_product(u, v)), "triangle area")
                    if not area:
                        continue
                    if face is not None:
                        mask, high, corners = face
                        key = tuple(sorted((x+(i >> 2), y+((i >> 1) & 1), z+(i & 1)) for i in corners))
                        # Defer to a lower-index neighbor only if it emitted this triangle.
                        if high:
                            (curr_x_faces if mask == 4 else curr_yz_faces).add(key)
                        elif key in (prev_x_faces if mask == 4 else curr_yz_faces):
                            continue
                    triangle_count += 1
                    if triangle_count > MAX_SURFACE_TRIANGLES:
                        raise KitError(f"Density surface exceeds {MAX_SURFACE_TRIANGLES} triangles")
                    mean = (a[3] if a[3] == b[3] == c[3] else
                            finite(math.fsum(p[3]/3.0 for p in triangle), "triangle mean ESP"))
                    if cell_origin is None:
                        cell_origin = grid_position(origin, vectors, x, y, z)
                    world_triangle = tuple(
                        (*(finite(o + d, "isosurface vertex coordinate") for o, d in zip(cell_origin, p[:3])), p[3])
                        for p in triangle)
                    yield area, mean, world_triangle
        prev_p, prev_d = next_p, next_d
        prev_x_faces = curr_x_faces
    # Resume iterators past the prescribed grid to check for extra data and finish hashes.
    for stream in (potential, density):
        for _ in stream:
            raise ParseError("Extra CUBE data")


def _extremum(vertex, unit, atoms):
    if vertex is None:
        return None
    position = list(vertex[:3])
    nearest = None
    if atoms:
        atom = min(atoms, key=lambda item: math.dist(item["position"], position))
        z = atom["atomic_number"]
        nearest = {"index": atom["index"], "atomic_number": z, "symbol": ELEMENT_ORDER[z-1] if z else None,
                   "distance_angstrom": finite(math.dist(atom["position"], position), "nearest-atom distance")}
    return {"value": vertex[3], "unit": unit, "position_angstrom": position, "nearest_atom": nearest}


class _Surface:
    """Two passes over triangle means, with area weights; extrema use vertices."""
    def __init__(self):
        self.count = 0
        self.area = [Sum() for _ in range(3)]
        self.integral = [Sum() for _ in range(3)]
        self.minimum = self.maximum = None
        self.mean_min = self.mean_max = None
        self.variance = [Sum() for _ in range(3)]
        self.deviation = Sum()
        self.polarity = Sum()
        self.histogram = [Sum() for _ in range(SURFACE_HIST_BINS)]

    def add(self, area, mean, vertices):
        self.count += 1
        self.area[0].add(area)
        self.integral[0].add(finite(mean*area, "surface integral"))
        if mean:
            sign = 1 if mean > 0 else 2
            self.area[sign].add(area)
            self.integral[sign].add(finite(mean*area, "signed surface integral"))
        self.mean_min = mean if self.mean_min is None else min(self.mean_min, mean)
        self.mean_max = mean if self.mean_max is None else max(self.mean_max, mean)
        for vertex in vertices:
            if self.minimum is None or vertex[3] < self.minimum[3]:
                self.minimum = vertex
            if self.maximum is None or vertex[3] > self.maximum[3]:
                self.maximum = vertex

    def averages(self):
        return [(self.mean_min if self.mean_min == self.mean_max else finite(i.value()/a.value(), "surface mean"))
                if a.value() else None for a, i in zip(self.area, self.integral)]

    def add_deviations(self, area, mean, averages):
        if not self.mean_min <= mean <= self.mean_max:
            raise ParseError("CUBE source changed between ESP surface passes")
        groups = (0, 1) if mean > 0 else (0, 2) if mean < 0 else (0,)
        for group in groups:
            delta = mean-averages[group]
            self.variance[group].add(finite((area*delta)*delta, "area-weighted surface variance"))
        self.deviation.add(finite(area*abs(mean-averages[0]), "surface mean absolute deviation"))
        self.polarity.add(finite(area*abs(mean), "surface mean absolute potential"))
        if self.mean_max > self.mean_min:
            span = finite(self.mean_max-self.mean_min, "surface potential range")
            index = min(SURFACE_HIST_BINS-1, int((mean-self.mean_min)/span*SURFACE_HIST_BINS))
            self.histogram[index].add(area)

    def _percentiles(self):
        if self.mean_min == self.mean_max:
            return [self.mean_min, self.mean_max]
        cumulative = Sum()
        span = self.mean_max-self.mean_min
        targets = iter((0.02*self.area[0].value(), 0.98*self.area[0].value()))
        target = next(targets)
        estimates = []
        for i, weight in enumerate(self.histogram):
            before = cumulative.value()
            area = weight.value()
            cumulative.add(area)
            while area and target <= cumulative.value():
                estimates.append(self.mean_min+(i+max(0.0, min(1.0, (target-before)/area)))/SURFACE_HIST_BINS*span)
                target = next(targets, None)
                if target is None:
                    return estimates
        return (estimates+[self.mean_max]*2)[:2]

    def report(self, cube, iso, unit):
        total, positive, negative = [s.value() for s in self.area]
        average, pos_average, neg_average = self.averages()
        var, pos_var, neg_var = [finite(v.value()/a, "surface variance") if a else None
                                 for v, a in zip(self.variance, (total, positive, negative))]
        # Politzer-Murray (2011) sigma_tot^2 is sigma_+^2 + sigma_-^2; keep the
        # pooled variance around overall_average separately as overall_variance.
        sigma_tot_sq = finite((pos_var or 0.0)+(neg_var or 0.0), "total surface variance") if total else None
        nu = None
        if pos_var is not None and neg_var is not None and max(pos_var, neg_var) > 0:
            scaled = min(pos_var, neg_var)/max(pos_var, neg_var)
            nu = scaled/(1+scaled)**2
        factor = cube.length_factor()*BOHR_TO_ANGSTROM
        atoms = [dict(atom, position=[finite(v*factor, "atom position conversion") for v in atom["position"]])
                 for atom in cube.atoms] if self.count else []
        ranges = {"percentile_2_98": None, "symmetric_98": None, "full_range": None}
        if self.count:
            estimates = self._percentiles()
            bound = max(abs(v) for v in estimates)
            ranges = {"percentile_2_98": estimates, "symmetric_98": [-bound, bound],
                      "full_range": [self.minimum[3], self.maximum[3]]}
        return {"triangle_count": self.count, "density_iso_e_per_bohr3": iso, "unit": unit,
                "total_area_angstrom2": total, "positive_area_angstrom2": positive, "negative_area_angstrom2": negative,
                "positive_area_fraction": positive/total if total else None, "negative_area_fraction": negative/total if total else None,
                "surface_min": _extremum(self.minimum, unit, atoms), "surface_max": _extremum(self.maximum, unit, atoms),
                "overall_average": average, "positive_average": pos_average, "negative_average": neg_average,
                "overall_variance": var, "sigma_pos_sq": pos_var, "sigma_neg_sq": neg_var, "sigma_tot_sq": sigma_tot_sq,
                "nu": nu, "nu_sigma_tot_sq": finite(nu*sigma_tot_sq, "Politzer nu*sigma_tot_sq") if nu is not None else None,
                "pi_internal_charge_separation": finite(self.deviation.value()/total, "surface Pi") if total else None,
                "mpi_molecular_polarity_index": finite(self.polarity.value()/total, "surface MPI") if total else None,
                "suggested_color_ranges": ranges}


def analyze_esp_cube(path, *, options=None, potential_convention="auto", output_convention="physical-esp",
                     esp_unit=None, density_cube=None, density_options=None, density_iso=0.001,
                     grid_atol=1e-6, grid_rtol=0.0, planar_axis="z", planar_csv=None, write_esp_cube=None):
    """Convert the potential and optionally characterize a sampled density isosurface.

    Surface averages and sign groups use triangle means; extrema use vertices.
    Two streamed passes provide centered moments and area-weighted color estimates.
    """
    if potential_convention not in INPUT_CONVENTIONS:
        raise KitError("Potential convention must be auto, cp2k-v-hartree or physical-esp")
    if output_convention not in ("physical-esp", "electron-potential"):
        raise KitError("Output convention must be physical-esp or electron-potential")
    if planar_axis not in ("x", "y", "z"):
        raise KitError("Plane axis must be x, y or z (native grid index)")
    density_iso = finite_parameter(density_iso, "density_iso")
    if density_iso <= 0:
        raise KitError("density_iso must be positive")
    grid_atol = finite_parameter(grid_atol, "grid_atol")
    grid_rtol = finite_parameter(grid_rtol, "grid_rtol")
    if grid_atol < 0 or grid_rtol < 0:
        raise KitError("CUBE grid tolerances must be nonnegative")
    with ExitStack() as stack:
        cube = stack.enter_context(CubeReader(path, options))
        cube.length_factor()  # Require known coordinates even without a spatial output.
        convention, input_unit, unit, sign, unit_factor = _conversion(cube, potential_convention, output_convention, esp_unit)
        density = None
        if density_cube is not None:
            density = stack.enter_context(CubeReader(density_cube, density_options))
            if density.scalar_type != "electron-density":
                raise KitError("ESP surface requires an electron-density CUBE")
            density_factor = density.density_factor()
            deviations = compare_cube_grids(cube, density, atol=grid_atol, rtol=grid_rtol)

        outputs = stack.enter_context(staged_cube_artifacts(esp_cube=write_esp_cube, planar_csv=planar_csv))
        stream = outputs["esp_cube"][2] if "esp_cube" in outputs else None
        if stream is not None:
            _write_header(stream, cube, output_convention, operation="cube-esp", scalar_unit=unit,
                          sign_conversion_applied=(sign == -1))
        planes = None
        if "planar_csv" in outputs:
            n, _, stride, geometry = plane_geometry(cube, planar_axis)
            planes = [_Moments() for _ in range(n)]

        raw, converted = _Moments(), _Moments()
        source_stats = Statistics()

        def convert(value):
            return finite(value*sign*unit_factor, "converted potential")

        def potential_values():
            for i, value in enumerate(cube.values()):
                source_stats.add(value)
                raw.add(value)
                result = convert(value)
                converted.add(result)
                if stream is not None:
                    write_scalar(stream, i, result, cube.shape[2])
                if planes is not None:
                    planes[(i//stride) % n].add(result)
                yield result

        if density is None:
            for _ in potential_values():
                pass
        else:
            density_stats = Statistics()

            def density_values():
                for value in density.values():
                    density_stats.add(value)
                    yield finite(value*density_factor, "electron density in e/bohr^3")

            surface = _Surface()
            for triangle in _surface_triangles(potential_values(), density_values(), cube, density_iso):
                surface.add(*triangle)
            if surface.count:
                means = surface.averages()
                with CubeReader(path, options) as potential_again, CubeReader(density_cube, density_options) as density_again:
                    if potential_again.shape != cube.shape or density_again.shape != density.shape:
                        raise ParseError("CUBE shape changed between ESP surface passes")
                    pot_values = (convert(v) for v in potential_again.values())
                    dens_values = (finite(v*density_factor, "electron density in e/bohr^3") for v in density_again.values())
                    for area, mean, _ in _surface_triangles(pot_values, dens_values, cube, density_iso):
                        surface.add_deviations(area, mean, means)
                    if potential_again.source != cube.source or density_again.source != density.source:
                        raise ParseError("CUBE source changed between ESP surface passes")

        source = cube.report(source_stats)
        warnings = list(source["warnings"])
        if POTENTIAL_REFERENCE_WARNING not in warnings:
            warnings.append(POTENTIAL_REFERENCE_WARNING)
        if cube.potential_convention is None:
            warnings.append("Input potential convention is a user assertion, not verified producer metadata.")
            if cube.scalar_unit == "unknown":
                warnings.append("Untagged potential values are assumed to be in atomic units.")
        report = {"schema_version": SCHEMA_VERSION, "generator": {"name": "cp2kkit", "version": __version__},
                  "operation": "esp_cube_analysis", "input": source, "warnings": warnings,
                  "potential_convention": convention, "output_convention": output_convention,
                  "applied_sign_factor": sign, "unit_conversion_factor": unit_factor,
                  "raw_statistics": raw.report(input_unit), "converted_statistics": converted.report(unit),
                  "validation": {"format_valid": True, "calculation_settings_verified": False,
                                 "work_function_verified": False, "all_electron_nuclear_esp": False}}
        if density is not None:
            report["density_input"] = density.report(density_stats)
            report["grid_comparison"] = {"atol_bohr": grid_atol, "rtol": grid_rtol, **deviations}
            report["surface_analysis"] = surface.report(cube, density_iso, unit)
            warnings.extend([
                "Density surface uses native cells without periodic closure; box-edge intersections can leave an open surface.",
                "Surface sign areas, moments and color percentiles use area-weighted triangle means. Percentiles are histogram estimates; extrema use vertices and nearest atoms use the unwrapped potential CUBE geometry."])
            if not surface.count:
                warnings.append("No nondegenerate density isosurface triangles were found in the sampled grid.")
        if stream is not None:
            report["esp_cube"] = artifact_metadata(outputs["esp_cube"], scalar_type=output_convention,
                                                   scalar_unit=unit, length_unit=cube.length_unit)
        if planes is not None:
            report["planar_csv"] = _write_planes(outputs["planar_csv"], planes, geometry, unit)
            warnings.append("Planar means retain the input reference zero; they do not establish a vacuum plateau or a work function.")
        for artifact in outputs.values():
            artifact[3].write(json_text(report))
    return report
