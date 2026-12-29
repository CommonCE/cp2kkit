"""Read-only parser and exporter for CP2K atomic population tables (.out and .voronoi).

Supports Mulliken, Lowdin, and Hirshfeld tables printed in CP2K output files
(both restricted RKS and spin-polarized UKS formats) as well as LibVori
*.voronoi text outputs. Never infers missing values or replaces malformed data
with zeros.
"""
import csv
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator, TextIO

from . import __version__
from .errors import KitError, ParseError
from .io import json_text, new_file, read_text
from .models import SCHEMA_VERSION, Evidence
from .parser import NUMBER, RUN_TYPE, VERSION, number

POPULATION_METHODS = ('mulliken', 'lowdin', 'hirshfeld', 'voronoi')

NUMERIC = re.compile(NUMBER, re.ASCII)
ELEMENT = re.compile(r'[A-Z][a-z]?')
START = re.compile(r'[ *]*PROGRAM STARTED AT\s+\S.*')
END = re.compile(r'[ *]*PROGRAM ENDED AT\s+\S.*')

MULLIKEN_HEADING = re.compile(r'Mulliken Population Analysis')
LOWDIN_HEADING = re.compile(r'LOWDIN POPULATION ANALYSIS')
HIRSHFELD_HEADING = re.compile(r'Hirshfeld Charges')

MULLIKEN_RKS_HEADER = re.compile(
    r'#\s+Atom\s+Element\s+Kind\s+Atomic population\s+Net charge'
)
MULLIKEN_UKS_HEADER = re.compile(
    r'#\s+Atom\s+Element\s+Kind\s+Atomic population\s*\(alpha,beta\)\s+Net charge\s+Spin moment'
)
MULLIKEN_RKS_TOTAL = re.compile(r'#\s+Total charge\s+(\S+)\s+(\S+)')
MULLIKEN_UKS_TOTAL = re.compile(r'#\s+Total charge and spin\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)')

HIRSHFELD_RKS_HEADER = re.compile(
    r'#\s*Atom\s+Element\s+Kind\s+Ref Charge\s+Population\s+Net charge'
)
HIRSHFELD_UKS_HEADER = re.compile(
    r'#\s*Atom\s+Element\s+Kind\s+Ref Charge\s+Population\s+Spin moment\s+Net charge'
)
HIRSHFELD_TOTAL = re.compile(r'Total Charge\s+(\S+)')
BORDER_LINE = re.compile(r'!-+-!')

VORONOI_STEP_LINE = re.compile(r'#\s*Step\s+(-?\d+)\s*,\s*Time\s+(\S+)\s*fs')
VORONOI_HEADER = re.compile(
    r'#\s*Atom\s+Z\s+Radius\s+Position\(X\)\s+Position\(Y\)\s+Position\(Z\)\s+'
    r'Voronoi_Volume\s+Z\(eff\)\s+Charge(?:\s+.*)?'
)

# IUPAC atomic symbols indexed by atomic number Z (1..118) for LibVori .voronoi files.
ATOMIC_SYMBOLS = (
    '',
    'H', 'He', 'Li', 'Be', 'B', 'C', 'N', 'O', 'F', 'Ne',
    'Na', 'Mg', 'Al', 'Si', 'P', 'S', 'Cl', 'Ar', 'K', 'Ca',
    'Sc', 'Ti', 'V', 'Cr', 'Mn', 'Fe', 'Co', 'Ni', 'Cu', 'Zn',
    'Ga', 'Ge', 'As', 'Se', 'Br', 'Kr', 'Rb', 'Sr', 'Y', 'Zr',
    'Nb', 'Mo', 'Tc', 'Ru', 'Rh', 'Pd', 'Ag', 'Cd', 'In', 'Sn',
    'Sb', 'Te', 'I', 'Xe', 'Cs', 'Ba', 'La', 'Ce', 'Pr', 'Nd',
    'Pm', 'Sm', 'Eu', 'Gd', 'Tb', 'Dy', 'Ho', 'Er', 'Tm', 'Yb',
    'Lu', 'Hf', 'Ta', 'W', 'Re', 'Os', 'Ir', 'Pt', 'Au', 'Hg',
    'Tl', 'Pb', 'Bi', 'Po', 'At', 'Rn', 'Fr', 'Ra', 'Ac', 'Th',
    'Pa', 'U', 'Np', 'Pu', 'Am', 'Cm', 'Bk', 'Cf', 'Es', 'Fm',
    'Md', 'No', 'Lr', 'Rf', 'Db', 'Sg', 'Bh', 'Hs', 'Mt', 'Ds',
    'Rg', 'Cn', 'Nh', 'Fl', 'Mc', 'Lv', 'Ts', 'Og',
)


@dataclass(frozen=True)
class AtomPopulation:
    atom_index: int
    element: str | None
    kind: int | None
    net_charge: float
    population: float | None = None
    population_alpha: float | None = None
    population_beta: float | None = None
    spin_moment: float | None = None
    reference_charge: float | None = None
    atomic_number: int | None = None
    radius_angstrom: float | None = None
    voronoi_volume_angstrom3: float | None = None
    z_eff: float | None = None
    dipole_au: tuple[float, float, float] | None = None
    line: int = 0


@dataclass
class PopulationTable:
    method: str
    segment: int
    occurrence: int
    spin_polarized: bool | None
    heading: Evidence
    footer: Evidence | None = None
    step: int | None = None
    time_fs: float | None = None
    atoms: list[AtomPopulation] = field(default_factory=list)
    reported_totals: dict[str, float | None] = field(default_factory=dict)
    computed_sums: dict[str, float | None] = field(default_factory=dict)
    charge_sum_discrepancy: float | None = None
    complete: bool = False
    diagnostics: list[Evidence] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class PopulationReport:
    source: dict
    source_format: str
    software: str
    software_version: str | None
    version_source: Evidence | None
    run_type: str | None
    run_type_source: Evidence | None
    tables: list[PopulationTable] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def methods_found(self) -> list[str]:
        return sorted({table.method for table in self.tables})

    @property
    def all_complete(self) -> bool:
        return bool(self.tables) and all(table.complete for table in self.tables)

    def to_dict(self) -> dict:
        return {
            'schema_version': SCHEMA_VERSION,
            'operation': 'population_observation',
            'parser': {'name': 'cp2kkit', 'version': __version__},
            'software': self.software,
            'software_version': self.software_version,
            'version_source': asdict(self.version_source) if self.version_source else None,
            'run_type': self.run_type,
            'run_type_source': asdict(self.run_type_source) if self.run_type_source else None,
            'source': dict(self.source),
            'source_format': self.source_format,
            'table_count': len(self.tables),
            'methods_found': self.methods_found,
            'all_complete': self.all_complete,
            'tables': [asdict(table) for table in self.tables],
            'warnings': list(self.warnings),
        }


def _parse_float(token: str, ev: Evidence) -> float:
    if not NUMERIC.fullmatch(token):
        raise ParseError(f'Malformed number at {ev.path}:{ev.line}: {token!r}')
    return number(token, ev)


def _issue(table: PopulationTable, ev: Evidence, message: str) -> None:
    table.diagnostics.append(ev)
    table.warnings.append(f'Line {ev.line}: {message}')


def _finalize_sums(table: PopulationTable) -> None:
    if not table.atoms:
        table.computed_sums = {
            'net_charge': None, 'population': None,
            'population_alpha': None, 'population_beta': None, 'spin_moment': None,
        }
        return
    net_sum = math.fsum(atom.net_charge for atom in table.atoms)
    pop_vals = [atom.population for atom in table.atoms if atom.population is not None]
    alpha_vals = [atom.population_alpha for atom in table.atoms if atom.population_alpha is not None]
    beta_vals = [atom.population_beta for atom in table.atoms if atom.population_beta is not None]
    spin_vals = [atom.spin_moment for atom in table.atoms if atom.spin_moment is not None]
    table.computed_sums = {
        'net_charge': net_sum,
        'population': math.fsum(pop_vals) if len(pop_vals) == len(table.atoms) else None,
        'population_alpha': math.fsum(alpha_vals) if len(alpha_vals) == len(table.atoms) else None,
        'population_beta': math.fsum(beta_vals) if len(beta_vals) == len(table.atoms) else None,
        'spin_moment': math.fsum(spin_vals) if len(spin_vals) == len(table.atoms) else None,
    }
    reported_net = table.reported_totals.get('net_charge')
    if reported_net is not None:
        table.charge_sum_discrepancy = net_sum - reported_net


def _segments(lines: list[str]) -> Iterator[tuple[int, int]]:
    begin = None
    have_version_or_table = False
    for i, raw in enumerate(lines):
        line = raw.strip()
        version = VERSION.match(line)
        is_heading = bool(
            MULLIKEN_HEADING.fullmatch(line)
            or LOWDIN_HEADING.fullmatch(line)
            or HIRSHFELD_HEADING.fullmatch(line)
        )
        if START.fullmatch(line) or (version and have_version_or_table):
            if begin is not None:
                yield begin, i
            begin, have_version_or_table = i, False
        if version or RUN_TYPE.match(line) or is_heading:
            if begin is None:
                begin = i
            if version or is_heading:
                have_version_or_table = True
        if END.fullmatch(line) and begin is not None:
            yield begin, i + 1
            begin, have_version_or_table = None, False
    if begin is not None:
        yield begin, len(lines)


def _parse_mulliken_or_lowdin(
    method: str,
    segment: int,
    occurrence: int,
    lines: list[str],
    start: int,
    stop: int,
    path: str,
) -> tuple[PopulationTable, int]:
    def ev(idx: int) -> Evidence:
        return Evidence(path, idx + 1, lines[idx])

    table = PopulationTable(method=method, segment=segment, occurrence=occurrence,
                            spin_polarized=None, heading=ev(start))
    i = start + 1
    while i < stop and not lines[i].strip():
        i += 1
    if i >= stop:
        _issue(table, table.heading, f'Truncated {method} table before column header')
        return table, i

    header = lines[i].strip()
    if MULLIKEN_RKS_HEADER.fullmatch(header):
        table.spin_polarized = False
    elif MULLIKEN_UKS_HEADER.fullmatch(header):
        table.spin_polarized = True
    else:
        _issue(table, ev(i), f'Unrecognized {method} column header')
        return table, i + 1

    i += 1
    expected_atom = 1
    footer_seen = False
    while i < stop:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            break
        if BORDER_LINE.fullmatch(stripped):
            break
        if stripped.startswith('#'):
            total_ev = ev(i)
            if not table.spin_polarized:
                m = MULLIKEN_RKS_TOTAL.fullmatch(stripped)
                if m is None:
                    _issue(table, total_ev, f'Malformed {method} total charge line')
                else:
                    try:
                        tot_pop = _parse_float(m[1], total_ev)
                        tot_net = _parse_float(m[2], total_ev)
                        table.reported_totals = {
                            'population': tot_pop, 'net_charge': tot_net,
                            'population_alpha': None, 'population_beta': None, 'spin_moment': None,
                        }
                        table.footer = total_ev
                        footer_seen = True
                    except ParseError:
                        _issue(table, total_ev, f'Invalid numeric value in {method} total line')
            else:
                m = MULLIKEN_UKS_TOTAL.fullmatch(stripped)
                if m is None:
                    _issue(table, total_ev, f'Malformed {method} total charge and spin line')
                else:
                    try:
                        tot_a = _parse_float(m[1], total_ev)
                        tot_b = _parse_float(m[2], total_ev)
                        tot_net = _parse_float(m[3], total_ev)
                        tot_spin = _parse_float(m[4], total_ev)
                        table.reported_totals = {
                            'population': tot_a + tot_b, 'net_charge': tot_net,
                            'population_alpha': tot_a, 'population_beta': tot_b, 'spin_moment': tot_spin,
                        }
                        table.footer = total_ev
                        footer_seen = True
                    except ParseError:
                        _issue(table, total_ev, f'Invalid numeric value in {method} total line')
            i += 1
            break

        tokens = stripped.split()
        row_ev = ev(i)
        expected_cols = 7 if table.spin_polarized else 5
        if len(tokens) != expected_cols:
            _issue(table, row_ev, f'Expected {expected_cols} columns in {method} row, found {len(tokens)}')
            i += 1
            continue
        if not tokens[0].isdigit() or not tokens[2].isdigit() or not ELEMENT.fullmatch(tokens[1]):
            _issue(table, row_ev, f'Malformed atom/element/kind fields in {method} row')
            i += 1
            continue
        atom_idx = int(tokens[0])
        kind_idx = int(tokens[2])
        if atom_idx != expected_atom:
            _issue(table, row_ev, f'Non-consecutive atom index {atom_idx} (expected {expected_atom})')
        expected_atom = atom_idx + 1
        try:
            if not table.spin_polarized:
                pop = _parse_float(tokens[3], row_ev)
                net = _parse_float(tokens[4], row_ev)
                table.atoms.append(AtomPopulation(
                    atom_index=atom_idx, element=tokens[1], kind=kind_idx,
                    net_charge=net, population=pop, line=row_ev.line,
                ))
            else:
                pop_a = _parse_float(tokens[3], row_ev)
                pop_b = _parse_float(tokens[4], row_ev)
                net = _parse_float(tokens[5], row_ev)
                spin = _parse_float(tokens[6], row_ev)
                table.atoms.append(AtomPopulation(
                    atom_index=atom_idx, element=tokens[1], kind=kind_idx,
                    net_charge=net, population=pop_a + pop_b,
                    population_alpha=pop_a, population_beta=pop_b,
                    spin_moment=spin, line=row_ev.line,
                ))
        except ParseError:
            _issue(table, row_ev, f'Invalid numeric value in {method} atom row')
        i += 1

    if not table.atoms:
        _issue(table, table.heading, f'No atom rows parsed in {method} table')
    if not footer_seen:
        _issue(table, table.heading, f'Missing total footer line in {method} table')
    _finalize_sums(table)
    table.complete = not table.diagnostics
    return table, i


def _parse_hirshfeld(
    segment: int,
    occurrence: int,
    lines: list[str],
    start: int,
    stop: int,
    path: str,
) -> tuple[PopulationTable, int]:
    def ev(idx: int) -> Evidence:
        return Evidence(path, idx + 1, lines[idx])

    table = PopulationTable(method='hirshfeld', segment=segment, occurrence=occurrence,
                            spin_polarized=None, heading=ev(start))
    i = start + 1
    while i < stop and not lines[i].strip():
        i += 1
    if i >= stop:
        _issue(table, table.heading, 'Truncated Hirshfeld table before column header')
        return table, i

    header = lines[i].strip()
    if HIRSHFELD_RKS_HEADER.fullmatch(header):
        table.spin_polarized = False
    elif HIRSHFELD_UKS_HEADER.fullmatch(header):
        table.spin_polarized = True
    else:
        _issue(table, ev(i), 'Unrecognized Hirshfeld column header')
        return table, i + 1

    i += 1
    expected_atom = 1
    footer_seen = False
    saw_blank_after_atoms = False
    while i < stop:
        stripped = lines[i].strip()
        if not stripped:
            if table.atoms:
                saw_blank_after_atoms = True
            i += 1
            continue
        if BORDER_LINE.fullmatch(stripped):
            i += 1
            break
        m_tot = HIRSHFELD_TOTAL.fullmatch(stripped)
        if m_tot is not None:
            total_ev = ev(i)
            try:
                tot_net = _parse_float(m_tot[1], total_ev)
                table.reported_totals = {
                    'population': None, 'net_charge': tot_net,
                    'population_alpha': None, 'population_beta': None, 'spin_moment': None,
                }
                table.footer = total_ev
                footer_seen = True
            except ParseError:
                _issue(table, total_ev, 'Invalid numeric value in Hirshfeld Total Charge line')
            i += 1
            break
        if saw_blank_after_atoms:
            # Stopped seeing atoms and hit something other than Total Charge or border
            break

        tokens = stripped.split()
        row_ev = ev(i)
        expected_cols = 8 if table.spin_polarized else 6
        if len(tokens) != expected_cols:
            _issue(table, row_ev, f'Expected {expected_cols} columns in Hirshfeld row, found {len(tokens)}')
            i += 1
            continue
        if not tokens[0].isdigit() or not tokens[2].isdigit() or not ELEMENT.fullmatch(tokens[1]):
            _issue(table, row_ev, 'Malformed atom/element/kind fields in Hirshfeld row')
            i += 1
            continue
        atom_idx = int(tokens[0])
        kind_idx = int(tokens[2])
        if atom_idx != expected_atom:
            _issue(table, row_ev, f'Non-consecutive atom index {atom_idx} (expected {expected_atom})')
        expected_atom = atom_idx + 1
        try:
            ref_q = _parse_float(tokens[3], row_ev)
            if not table.spin_polarized:
                pop = _parse_float(tokens[4], row_ev)
                net = _parse_float(tokens[5], row_ev)
                table.atoms.append(AtomPopulation(
                    atom_index=atom_idx, element=tokens[1], kind=kind_idx,
                    net_charge=net, population=pop, reference_charge=ref_q, line=row_ev.line,
                ))
            else:
                # CP2K UKS Hirshfeld column order is: Ref Charge, Pop(alpha), Pop(beta), Spin moment, Net charge
                pop_a = _parse_float(tokens[4], row_ev)
                pop_b = _parse_float(tokens[5], row_ev)
                spin = _parse_float(tokens[6], row_ev)
                net = _parse_float(tokens[7], row_ev)
                table.atoms.append(AtomPopulation(
                    atom_index=atom_idx, element=tokens[1], kind=kind_idx,
                    net_charge=net, population=pop_a + pop_b,
                    population_alpha=pop_a, population_beta=pop_b,
                    spin_moment=spin, reference_charge=ref_q, line=row_ev.line,
                ))
        except ParseError:
            _issue(table, row_ev, 'Invalid numeric value in Hirshfeld atom row')
        i += 1

    if not table.atoms:
        _issue(table, table.heading, 'No atom rows parsed in Hirshfeld table')
    if not footer_seen:
        _issue(table, table.heading, 'Missing Total Charge footer line in Hirshfeld table')
    _finalize_sums(table)
    table.complete = not table.diagnostics
    return table, i


def _looks_like_voronoi(lines: list[str]) -> bool:
    for line in lines[:12]:
        if VORONOI_HEADER.fullmatch(line.strip()):
            return True
    return False


def _parse_voronoi_lines(lines: list[str], source: dict) -> PopulationReport:
    path = source['path']

    def ev(idx: int) -> Evidence:
        return Evidence(path, idx + 1, lines[idx])

    tables: list[PopulationTable] = []
    i = 0
    n_lines = len(lines)
    occ = 0
    while i < n_lines:
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue
        if not stripped.isdigit():
            raise ParseError(f'Unexpected Voronoi frame atom count at {path}:{i + 1}: {stripped!r}')
        expected_natoms = int(stripped)
        if expected_natoms < 1:
            raise ParseError(f'Nonpositive Voronoi atom count at {path}:{i + 1}')
        occ += 1
        frame_start = i
        i += 1
        step_val = None
        time_val = None
        time_issue_ev = None
        header_idx = None
        while i < n_lines and lines[i].strip().startswith('#'):
            sline = lines[i].strip()
            if m_step := VORONOI_STEP_LINE.fullmatch(sline):
                step_val = int(m_step[1])
                try:
                    time_val = _parse_float(m_step[2], ev(i))
                except ParseError:
                    time_val = None
                    time_issue_ev = ev(i)
            elif VORONOI_HEADER.fullmatch(sline):
                header_idx = i
                i += 1
                break
            i += 1
        heading_ev = ev(header_idx if header_idx is not None else frame_start)
        table = PopulationTable(
            method='voronoi', segment=1, occurrence=occ, spin_polarized=False,
            heading=heading_ev, step=step_val, time_fs=time_val,
        )
        if time_issue_ev is not None:
            _issue(table, time_issue_ev, 'Malformed simulation time in Voronoi frame header')
        if header_idx is None:
            _issue(table, heading_ev, 'Missing LibVori column header in Voronoi frame')
            tables.append(table)
            break

        expected_atom = 1
        rows_read = 0
        while i < n_lines and rows_read < expected_natoms:
            sline = lines[i].strip()
            if not sline:
                break
            tokens = sline.split()
            row_ev = ev(i)
            if len(tokens) < 12:
                _issue(table, row_ev, f'Expected at least 12 columns in Voronoi row, found {len(tokens)}')
                i += 1
                rows_read += 1
                continue
            if not tokens[0].isdigit() or not tokens[1].isdigit():
                _issue(table, row_ev, 'Malformed atom index or atomic number Z in Voronoi row')
                i += 1
                rows_read += 1
                continue
            atom_idx = int(tokens[0])
            z_num = int(tokens[1])
            symbol = ATOMIC_SYMBOLS[z_num] if 1 <= z_num < len(ATOMIC_SYMBOLS) else None
            if atom_idx != expected_atom:
                _issue(table, row_ev, f'Non-consecutive atom index {atom_idx} (expected {expected_atom})')
            expected_atom = atom_idx + 1
            try:
                radius = _parse_float(tokens[2], row_ev)
                _parse_float(tokens[3], row_ev)
                _parse_float(tokens[4], row_ev)
                _parse_float(tokens[5], row_ev)
                vol = _parse_float(tokens[6], row_ev)
                z_eff = _parse_float(tokens[7], row_ev)
                charge = _parse_float(tokens[8], row_ev)
                dx = _parse_float(tokens[9], row_ev)
                dy = _parse_float(tokens[10], row_ev)
                dz = _parse_float(tokens[11], row_ev)
                pop = z_eff - charge
                table.atoms.append(AtomPopulation(
                    atom_index=atom_idx, element=symbol, kind=None,
                    net_charge=charge, population=pop,
                    atomic_number=z_num, radius_angstrom=radius,
                    voronoi_volume_angstrom3=vol, z_eff=z_eff,
                    dipole_au=(dx, dy, dz), line=row_ev.line,
                ))
            except ParseError:
                _issue(table, row_ev, 'Invalid numeric value in Voronoi atom row')
            i += 1
            rows_read += 1

        if len(table.atoms) != expected_natoms:
            _issue(table, heading_ev, f'Expected {expected_natoms} atoms in Voronoi frame, parsed {len(table.atoms)}')
        table.reported_totals = {
            'population': None, 'net_charge': None,
            'population_alpha': None, 'population_beta': None, 'spin_moment': None,
        }
        _finalize_sums(table)
        table.complete = not table.diagnostics
        tables.append(table)

    if not tables:
        raise ParseError(f'No Voronoi population frames found in {path}')
    return PopulationReport(
        source=source, source_format='cp2k_voronoi', software='CP2K',
        software_version=None, version_source=None, run_type=None, run_type_source=None,
        tables=tables,
        warnings=['LibVori .voronoi files integrate total electron density without spin-channel separation.'],
    )


def parse_population_text(
    text: str,
    source: dict,
    *,
    method: str | None = None,
    segment: int | None = None,
    last_only: bool = False,
) -> PopulationReport:
    """Parse CP2K Mulliken/Lowdin/Hirshfeld (.out) or LibVori (.voronoi) tables from text."""
    if method is not None:
        method = method.strip().lower()
        if method not in POPULATION_METHODS:
            raise KitError(f'Unsupported population method: {method!r} (expected {", ".join(POPULATION_METHODS)})')
    if segment is not None and (type(segment) is not int or segment < 1):
        raise KitError('Segment selector must be a positive integer')
    if type(last_only) is not bool:
        raise KitError('last_only must be Boolean')

    lines = text.splitlines()
    segment_meta: dict[int, tuple[str | None, Evidence | None, str | None, Evidence | None]] = {}
    if _looks_like_voronoi(lines):
        report = _parse_voronoi_lines(lines, source)
    else:
        path = source['path']
        software_version = None
        version_source = None
        run_type = None
        run_type_source = None
        tables: list[PopulationTable] = []
        seg_ranges = list(_segments(lines)) or [(0, len(lines))]
        for seg_idx, (seg_start, seg_stop) in enumerate(seg_ranges, 1):
            counts = {'mulliken': 0, 'lowdin': 0, 'hirshfeld': 0}
            seg_ver = seg_ver_src = seg_rt = seg_rt_src = None
            i = seg_start
            while i < seg_stop:
                stripped = lines[i].strip()
                if seg_ver_src is None and (m := VERSION.match(stripped)):
                    seg_ver = m[1].strip()
                    seg_ver_src = Evidence(path, i + 1, lines[i])
                    if version_source is None:
                        software_version, version_source = seg_ver, seg_ver_src
                if seg_rt_src is None and (m := RUN_TYPE.match(stripped)):
                    seg_rt = m[1].strip()
                    seg_rt_src = Evidence(path, i + 1, lines[i])
                    if run_type_source is None:
                        run_type, run_type_source = seg_rt, seg_rt_src
                if MULLIKEN_HEADING.fullmatch(stripped):
                    counts['mulliken'] += 1
                    tbl, i = _parse_mulliken_or_lowdin('mulliken', seg_idx, counts['mulliken'], lines, i, seg_stop, path)
                    tables.append(tbl)
                    continue
                if LOWDIN_HEADING.fullmatch(stripped):
                    counts['lowdin'] += 1
                    tbl, i = _parse_mulliken_or_lowdin('lowdin', seg_idx, counts['lowdin'], lines, i, seg_stop, path)
                    tables.append(tbl)
                    continue
                if HIRSHFELD_HEADING.fullmatch(stripped):
                    counts['hirshfeld'] += 1
                    tbl, i = _parse_hirshfeld(seg_idx, counts['hirshfeld'], lines, i, seg_stop, path)
                    tables.append(tbl)
                    continue
                i += 1
            segment_meta[seg_idx] = (seg_ver, seg_ver_src, seg_rt, seg_rt_src)
        if not tables:
            raise ParseError(f'No CP2K Mulliken, Lowdin, or Hirshfeld population tables found in {path}')
        report = PopulationReport(
            source=source, source_format='cp2k_output', software='CP2K',
            software_version=software_version, version_source=version_source,
            run_type=run_type, run_type_source=run_type_source, tables=tables,
        )

    filtered = report.tables
    if segment is not None:
        filtered = [t for t in filtered if t.segment == segment]
    if method is not None:
        filtered = [t for t in filtered if t.method == method]
    if last_only and filtered:
        last_by_key: dict[tuple[int, str], PopulationTable] = {}
        for t in filtered:
            last_by_key[(t.segment, t.method)] = t
        filtered = [t for t in filtered if last_by_key[(t.segment, t.method)] is t]
    if not filtered:
        raise ParseError('No population tables matched the requested segment/method filter')
    report.tables = filtered
    if report.source_format == 'cp2k_output':
        selected_segs = {t.segment for t in filtered}
        if len(selected_segs) == 1:
            sel_seg = next(iter(selected_segs))
            if sel_seg in segment_meta:
                seg_ver, seg_ver_src, seg_rt, seg_rt_src = segment_meta[sel_seg]
                report.software_version = seg_ver
                report.version_source = seg_ver_src
                report.run_type = seg_rt
                report.run_type_source = seg_rt_src
    return report


def parse_population(
    path: str | Path,
    *,
    method: str | None = None,
    segment: int | None = None,
    last_only: bool = False,
) -> PopulationReport:
    """Read and parse atomic population tables from a CP2K .out or .voronoi file."""
    text, source = read_text(path)
    return parse_population_text(text, source, method=method, segment=segment, last_only=last_only)


def write_population(stream: TextIO, report: PopulationReport, fmt: str = 'json') -> None:
    """Write a PopulationReport as schema 0.1.0 JSON or long-form CSV."""
    if fmt == 'json':
        stream.write(json_text(report.to_dict()))
        return
    if fmt != 'csv':
        raise KitError(f'Unsupported population export format: {fmt!r} (expected json or csv)')
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow([
        'source', 'method', 'segment', 'occurrence', 'step', 'complete',
        'spin_polarized', 'atom_index', 'element', 'kind',
        'population', 'population_alpha', 'population_beta',
        'spin_moment', 'reference_charge', 'net_charge',
        'voronoi_volume_angstrom3', 'z_eff', 'line',
    ])
    src = report.source['path']
    for table in report.tables:
        for atom in table.atoms:
            writer.writerow([
                src, table.method, table.segment, table.occurrence,
                '' if table.step is None else table.step,
                table.complete, table.spin_polarized,
                atom.atom_index, '' if atom.element is None else atom.element,
                '' if atom.kind is None else atom.kind,
                '' if atom.population is None else format(atom.population, '.10g'),
                '' if atom.population_alpha is None else format(atom.population_alpha, '.10g'),
                '' if atom.population_beta is None else format(atom.population_beta, '.10g'),
                '' if atom.spin_moment is None else format(atom.spin_moment, '.10g'),
                '' if atom.reference_charge is None else format(atom.reference_charge, '.10g'),
                format(atom.net_charge, '.10g'),
                '' if atom.voronoi_volume_angstrom3 is None else format(atom.voronoi_volume_angstrom3, '.10g'),
                '' if atom.z_eff is None else format(atom.z_eff, '.10g'),
                atom.line,
            ])


def export_population(path: str | Path, report: PopulationReport, fmt: str = 'json') -> Path:
    """Exclusively write a PopulationReport to a new JSON or CSV file."""
    if fmt not in {'json', 'csv'}:
        raise KitError(f'Unsupported population export format: {fmt!r} (expected json or csv)')
    target = Path(path)
    with new_file(target) as handle:
        write_population(handle, report, fmt)
    return target.resolve()
