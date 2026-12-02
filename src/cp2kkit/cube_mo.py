"""Streaming post-processing of a single real, signed molecular orbital per CUBE."""
import csv
import math

from . import __version__
from .cube import (BOHR_TO_ANGSTROM, CubeOptions, CubeReader, Statistics, Sum,
                   _write_header, angstrom_grid, artifact_metadata, finite, finite_parameter,
                   grid_position, plane_geometry, staged_cube_artifacts, write_scalar)
from .errors import KitError
from .io import json_text
from .models import SCHEMA_VERSION

DEFAULT_FRACTIONS = (0.50, 0.80, 0.85, 0.90)
PLANAR_COLUMNS = ("index", "distance_angstrom", "mean_orbital_density_per_angstrom3",
                  "slab_probability", "cumulative_probability")
HIST_LOG_MIN = -10
HIST_LOG_MAX = 3
BINS_PER_DECADE = 200
HIST_BINS = (HIST_LOG_MAX-HIST_LOG_MIN)*BINS_PER_DECADE
VALIDATION = {"format_valid": True, "scf_convergence_verified": False,
              "virtual_convergence_verified": False, "phase_arbitrary": True}


def _fraction(value):
    value = finite_parameter(value, "Enclosed fraction")
    if not 0 < value < 1:
        raise KitError("Enclosed fractions must lie strictly between zero and one")
    return value


def _parameters(iso, fractions, target, norm_atol):
    if iso is not None:
        iso = finite_parameter(iso, "iso")
        if iso <= 0:
            raise KitError("iso must be positive")
    try:
        fractions = tuple(_fraction(value) for value in fractions)
    except TypeError as exc:
        raise KitError("enclose_fractions must be an iterable of fractions") from exc
    target = _fraction(target) if target is not None else None
    if target is None and not fractions:
        raise KitError("At least one enclosed fraction or a target fraction is required")
    norm_atol = finite_parameter(norm_atol, "norm_atol")
    if norm_atol < 0:
        raise KitError("norm_atol must be nonnegative")
    return iso, fractions, target, norm_atol


def _hist_index(magnitude):
    if magnitude < 1e-10:
        return 0
    if magnitude >= 1e3:
        return HIST_BINS+1
    return 1 + min(HIST_BINS-1, math.floor((math.log10(magnitude)-HIST_LOG_MIN)*BINS_PER_DECADE))


def _recommendations(histogram, fractions, total, primary):
    # Traverse from largest amplitude down. Each recommendation uses the
    # lower edge of the bin that first reaches the requested probability.
    # The underflow bin has no meaningful positive edge.
    cumulative = Sum()
    ordered = iter(sorted(set((*fractions, primary))))
    target = next(ordered, None)
    estimates = {}
    if total:
        for index in range(HIST_BINS+1, -1, -1):
            cumulative.add(histogram[index].value())
            fraction = min(1.0, cumulative.value()/total)
            while target is not None and fraction >= target:
                edge = 10**(HIST_LOG_MIN+(index-1)/BINS_PER_DECADE) if index else None
                estimates[target] = (edge, fraction if edge is not None else None)
                target = next(ordered, None)
            if target is None:
                break

    def row(fraction):
        iso, enclosed = estimates.get(fraction, (None, None))
        return {"target_enclose_fraction": fraction, "iso": iso, "estimated_enclosed_fraction": enclosed,
                "method": "log_histogram_estimate", "unit": "bohr^(-3/2)"}

    return [row(f) for f in fractions], row(primary)["iso"]


def _default_display_iso(primary, minimum, maximum, max_abs):
    if primary is None or minimum == maximum or max_abs == 0:
        return None
    if minimum < primary < maximum or minimum < -primary < maximum:
        return primary
    if minimum < 0 < maximum:
        candidate = 0.99*max_abs
        return candidate if minimum < candidate < maximum or minimum < -candidate < maximum else None
    lower, upper = (minimum, maximum) if minimum >= 0 else (-maximum, -minimum)
    candidate = max(0.99*upper, 0.5*(lower+upper))
    return candidate if lower < candidate < upper else None


def _default_display_iso_for_sign(primary, minimum, maximum, max_abs, iso_sign):
    if iso_sign == "both":
        return _default_display_iso(primary, minimum, maximum, max_abs)
    if iso_sign == "neg":
        minimum, maximum = -maximum, -minimum
    if primary is None or minimum == maximum or maximum <= 0:
        return None
    lower, upper = max(0.0, minimum), maximum
    if lower < primary < upper:
        return primary
    mid = 0.5 * (lower + upper)
    return mid if lower < mid < upper else None


def resolve_display_iso(report, iso_sign="both", explicit_iso=None):
    """Return (viewer isovalue, source, extra warning) for a single orbital report."""
    if explicit_iso is not None:
        return explicit_iso, "explicit", None
    isosurfaces = report["isosurface_analysis"]
    iso = isosurfaces["default_display_iso_by_sign"][iso_sign]
    if iso_sign == "both":
        if iso is None:
            return None, "none", None
        source = "default_display_iso" if isosurfaces["default_display_iso_adjusted"] else "primary_recommended_iso"
        return iso, source, None
    if iso is None:
        warning = (f"No drawable {iso_sign} lobe is available by default for --iso-sign {iso_sign}; "
                   "no default isovalue was passed to the viewer.")
        return None, "none", warning
    if iso == isosurfaces["primary_recommended_iso"]:
        return iso, "primary_recommended_iso", None
    warning = (f"The display isovalue for --iso-sign {iso_sign} was adjusted to {iso:.8g} bohr^(-3/2) "
               "to stay inside the requested lobe; the probability estimate is unchanged.")
    return iso, "sign_adjusted_default_display_iso", warning


def _write_planes(artifact, planes, geometry, points, voxel_bohr, voxel_angstrom):
    writer = csv.writer(artifact[2], lineterminator="\n")
    writer.writerow(PLANAR_COLUMNS)
    cumulative = Sum()
    for index, plane in enumerate(planes):
        weight = plane.value()
        slab = finite(weight*voxel_bohr, "slab probability")
        cumulative.add(slab)
        distance = finite(geometry["origin_projection_angstrom"]+index*geometry["plane_spacing_angstrom"],
                          "plane position")
        mean = finite((weight/points)*voxel_bohr/voxel_angstrom, "plane mean orbital density")
        writer.writerow([index, *(format(v, ".17g") for v in (distance, mean, slab, cumulative.value()))])
    return artifact_metadata(artifact, columns=list(PLANAR_COLUMNS), **geometry)


def analyze_mo_cube(path, *, options=None, iso=None, enclose_fractions=DEFAULT_FRACTIONS,
                    target_enclose_fraction=None, norm_atol=0.02, planar_axis="z",
                    write_density_cube=None, planar_csv=None):
    """Analyze signed amplitude and sampled |psi|^2 without retaining grid values."""
    iso, fractions, target, norm_atol = _parameters(iso, enclose_fractions, target_enclose_fraction, norm_atol)
    if planar_axis not in ("x", "y", "z"):
        raise KitError("Plane axis must be x, y or z (native grid index)")
    primary = target if target is not None else (0.85 if 0.85 in fractions else fractions[0])
    with CubeReader(path, options) as cube, staged_cube_artifacts(
            density_cube=write_density_cube, planar_csv=planar_csv) as outputs:
        if cube.scalar_type != "orbital-amplitude" or cube.scalar_unit != "bohr^(-3/2)" or cube.length_unit is None:
            raise KitError("MO analysis requires orbital-amplitude in bohr^(-3/2) and a known CUBE length unit")
        voxel_bohr = finite(cube.voxel_volume*cube.length_factor()**3, "voxel volume in bohr^3")
        voxel_angstrom = finite(voxel_bohr*BOHR_TO_ANGSTROM**3, "voxel volume in angstrom^3")
        if voxel_angstrom == 0:
            raise KitError("Zero voxel volume after unit conversion")
        origin, vectors = angstrom_grid(cube)
        _, ny, nz = cube.shape
        if "density_cube" in outputs:
            density_stream = outputs["density_cube"][2]
            _write_header(density_stream, cube, "orbital-density", operation="cube-mo", scalar_unit="bohr^(-3)")
        else:
            density_stream = None
        planes = None
        if "planar_csv" in outputs:
            n, plane_points, stride, geometry = plane_geometry(cube, planar_axis)
            planes = [Sum() for _ in range(n)]

        stats = Statistics()
        squares, positive, negative, enclosed = (Sum() for _ in range(4))
        ipr_scale = 0.0
        scaled_sq, scaled_fourth = Sum(), Sum()
        centroid = [0.0]*3
        deviations = [Sum() for _ in range(3)]
        histogram = [Sum() for _ in range(HIST_BINS+2)]
        pos_count = neg_count = 0
        for index, value in enumerate(cube.values()):
            stats.add(value)
            square = finite(value*value, "squared orbital amplitude")
            if density_stream is not None:
                write_scalar(density_stream, index, square, nz)
            if planes is not None:
                planes[(index//stride) % n].add(square)
            magnitude = abs(value)
            if iso is not None and magnitude >= iso:
                enclosed.add(square)
                if value > 0:
                    pos_count += 1
                else:
                    neg_count += 1
            if square == 0:
                continue
            previous = squares.value()
            squares.add(square)
            running_total = squares.value()
            # Normalize the second and fourth powers to the running peak amplitude.
            if magnitude > ipr_scale:
                if ipr_scale > 0:
                    ratio_sq = (ipr_scale / magnitude) ** 2
                    old_sq, old_fourth = scaled_sq.value(), scaled_fourth.value()
                    scaled_sq, scaled_fourth = Sum(), Sum()
                    scaled_sq.add(old_sq * ratio_sq)
                    scaled_fourth.add(old_fourth * (ratio_sq * ratio_sq))
                ipr_scale = magnitude
            u = magnitude / ipr_scale
            u2 = u * u
            scaled_sq.add(u2)
            scaled_fourth.add(u2 * u2)
            (positive if value > 0 else negative).add(square)
            histogram[_hist_index(magnitude)].add(square)
            i, rem = divmod(index, ny*nz)
            j, k = divmod(rem, nz)
            # Weighted Welford moments on displacements, not absolute coordinates.
            point = grid_position((0.0, 0.0, 0.0), vectors, i, j, k)
            ratio = square/running_total
            moment_weight = square*(previous/running_total)
            for axis, x in enumerate(point):
                delta = x-centroid[axis]
                centroid[axis] = finite(centroid[axis]+ratio*delta, "orbital centroid displacement")
                if moment_weight:
                    deviations[axis].add(finite((moment_weight*delta)*delta, "orbital central moment"))

        total = squares.value()
        norm = finite(total*voxel_bohr, "orbital probability")
        difference = abs(norm-1.0)
        ipr = (finite((scaled_sq.value() ** 2 / scaled_fourth.value()) * voxel_bohr, "participation volume")
               if norm and ipr_scale > 0 else None)
        std = [math.sqrt(finite(m.value()/total, "orbital spatial variance")) for m in deviations] if norm else None
        source = cube.report(stats)
        warnings = list(source["warnings"])
        phase_warning = "MO values are signed amplitudes, not electron density; orbital phase is arbitrary."
        if phase_warning not in warnings:
            warnings.append(phase_warning)
        warnings.append("Raw-grid moments do not unwrap periodic boundaries or recenter the orbital; a periodic shift can change the centroid and width.")
        if difference > norm_atol:
            warnings.append("Sampled orbital normalization is outside tolerance; check grid stride, finite-box tails and the orbital source. No rescaling applied.")
        recommendations, primary_iso = _recommendations(histogram, fractions, total, primary)
        if total and (primary_iso is None or any(row["iso"] is None for row in recommendations)):
            warnings.append("Some isovalue targets fall in the histogram underflow bin; no positive threshold can be estimated for them.")
        max_abs = max(abs(stats.minimum), abs(stats.maximum))
        display_iso_by_sign = {
            sign: _default_display_iso_for_sign(primary_iso, stats.minimum, stats.maximum, max_abs, sign)
            for sign in ("both", "pos", "neg")
        }
        display_iso = display_iso_by_sign["both"]
        display_adjusted = primary_iso is not None and display_iso != primary_iso
        if stats.minimum == stats.maximum:
            warnings.append("The orbital field is constant; no drawable default display isovalue is available.")
        elif primary_iso is not None and display_iso is None:
            warnings.append("No strictly interior binary64 default display isovalue is available; "
                            "no default isovalue will be passed to the viewer.")
        elif display_adjusted:
            warnings.append("The default display isovalue was adjusted to lie inside the orbital amplitude range; the probability estimate is unchanged.")
        report = {"schema_version": SCHEMA_VERSION, "generator": {"name": "cp2kkit", "version": __version__},
                  "operation": "mo_cube_analysis", "input": source, "orbital_header": cube.orbital_header,
                  "validation": dict(VALIDATION), "warnings": warnings,
                  "amplitude_statistics": {"value_count": stats.count, "minimum": stats.minimum, "maximum": stats.maximum,
                                           "max_abs": max_abs,
                                           "signed_integral": source["statistics"]["integral"], "unit": cube.scalar_unit},
                  "normalization": {"l2_norm": norm, "expected_norm": 1.0, "deviation_from_unit": difference,
                                    "norm_atol": norm_atol, "within_tolerance": difference <= norm_atol,
                                    "positive_lobe_weight": finite(positive.value()*voxel_bohr, "positive lobe probability"),
                                    "negative_lobe_weight": finite(negative.value()*voxel_bohr, "negative lobe probability"),
                                    "positive_fraction": positive.value()/total if norm else None,
                                    "negative_fraction": negative.value()/total if norm else None, "phase_arbitrary": True},
                  "localization": {"inverse_participation_volume_bohr3": ipr,
                                   "inverse_participation_volume_angstrom3": None if ipr is None else ipr*BOHR_TO_ANGSTROM**3,
                                   "raw_grid_centroid_angstrom": [finite(o+c, "orbital centroid") for o, c in zip(origin, centroid)] if norm else None,
                                   "raw_grid_std_angstrom": std,
                                   "raw_grid_rms_radius_angstrom": finite(math.hypot(*std), "orbital RMS radius") if std is not None else None},
                  "isosurface_analysis": {
                      "requested_iso": iso,
                      "enclosed_fraction": enclosed.value()/total if iso is not None and norm else None,
                      "enclosed_probability": finite(enclosed.value()*voxel_bohr, "enclosed probability") if iso is not None else None,
                      "enclosed_volume_angstrom3": finite((pos_count+neg_count)*voxel_angstrom, "enclosed volume") if iso is not None else None,
                      "positive_voxel_count": pos_count if iso is not None else None,
                      "negative_voxel_count": neg_count if iso is not None else None,
                      "recommended_isosurfaces": recommendations, "primary_target_enclose_fraction": primary,
                      "primary_recommended_iso": primary_iso, "default_display_iso": display_iso,
                      "default_display_iso_adjusted": display_adjusted,
                      "default_display_iso_by_sign": display_iso_by_sign}}
        if density_stream is not None:
            report["density_cube"] = artifact_metadata(outputs["density_cube"], scalar_type="orbital-density",
                                                       scalar_unit="bohr^(-3)", length_unit=cube.length_unit)
        if planes is not None:
            report["planar_csv"] = _write_planes(outputs["planar_csv"], planes, geometry, plane_points, voxel_bohr, voxel_angstrom)
            warnings.append("Planar CSV uses native skew-cell planes and full voxel weights from the input origin.")
        for artifact in outputs.values():
            artifact[3].write(json_text(report))
    return report


def analyze_mo_cubes(paths, *, options=None, iso=None, enclose_fractions=DEFAULT_FRACTIONS,
                     target_enclose_fraction=None, norm_atol=0.02):
    """Analyze in caller order; sort the index by spin, absolute MO and path."""
    paths = list(paths)
    if not paths:
        raise KitError("At least one MO CUBE is required")
    iso, fractions, target, norm_atol = _parameters(iso, enclose_fractions, target_enclose_fraction, norm_atol)
    if options is None or isinstance(options, CubeOptions):
        options = [options]*len(paths)
    if len(options) != len(paths):
        raise KitError("Per-input options must match the number of input files")
    orbitals = [analyze_mo_cube(path, options=opt, iso=iso, enclose_fractions=fractions,
                                target_enclose_fraction=target, norm_atol=norm_atol)
                for path, opt in zip(paths, options)]
    summary = []
    for index, report in enumerate(orbitals):
        header = report["orbital_header"] or {}
        isosurfaces = report["isosurface_analysis"]
        summary.append({"input_index": index, "path": report["input"]["source"]["path"],
                        "mo_index": header.get("mo_index"), "spin_channel": header.get("spin_channel"),
                        "frontier_kind": header.get("frontier_kind"), "l2_norm": report["normalization"]["l2_norm"],
                        "within_tolerance": report["normalization"]["within_tolerance"],
                        "primary_recommended_iso": isosurfaces["primary_recommended_iso"],
                        "default_display_iso": isosurfaces["default_display_iso"]})
    summary.sort(key=lambda row: (row["spin_channel"] is None, row["spin_channel"],
                                  row["mo_index"] is None, row["mo_index"], row["path"], row["input_index"]))
    return {"schema_version": SCHEMA_VERSION, "generator": {"name": "cp2kkit", "version": __version__},
            "operation": "mo_cube_analysis", "validation": dict(VALIDATION), "orbitals": orbitals, "summary": summary}
