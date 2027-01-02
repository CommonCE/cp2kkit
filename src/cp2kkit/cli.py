"""CLI exit codes: 0 OK, 2 usage/I/O, 3 ambiguity, 4 parse, 5 collision,
6 missing optional dependency, 7 quality not passed with --strict.
"""
import argparse
import os
import sys
from contextlib import nullcontext
from pathlib import Path

from . import __version__
from .cube import DIALECTS, SCALAR_TYPES, SCALAR_UNITS, CubeOptions, check_cube, diff_cubes
from .cube_esp import INPUT_CONVENTIONS, analyze_esp_cube
from .cube_mo import analyze_mo_cube, analyze_mo_cubes, resolve_display_iso
from .cube_profile import write_planar_profile
from .discovery import discover, resolve_output
from .errors import KitError, OutputExists
from .export import export_structure_files, write_csv
from .io import json_text, new_file
from .basis_registry import DEFAULT_BASIS, parse_basis
from .inputgen import (CP2K_VERSIONS, FUNCTIONALS, PERIODICITIES, POISSON_SOLVERS, RUN_TYPES,
                       TRAJECTORY_FORMATS, InputSettings, write_input)
from .models import SCHEMA_VERSION
from .parser import parse_output
from .plot import plot_run
from .quality import quality_report
from .structure import read_structure
from .spin_settings import parse_dft_plus_u, parse_magnetism
from .method_profiles import parse_basis_overrides
from .constraints import parse_fixed_atoms
from .functional_registry import parse_functional
from .auxiliary_basis import DEFAULT_AUXILIARY_BASIS, parse_auxiliary_basis
from .trajectory import DEFAULT_ENERGY_TOL_HARTREE, match_trajectory, select_matched_frame
from .viewer import (COLORMAPS, CUBE_LENGTH_UNITS, DISPLAY_MODES, ISO_PALETTES, ISO_SIGNS,
                     ISO_STYLES, VIEW_AXES, esp_view_options, launch_viewer, render_esp_surface_png,
                     render_mo_cube_png, require_x11_display, view_checked_cube, view_esp_surface, view_matched_structure,
                     view_mo_cube, view_structure, view_vibration_scene)


def _add_cube_options(parser, prefix='', *, default='auto'):
    parser.add_argument(f'--{prefix}dialect', choices=DIALECTS, default=default,
                        help='auto recognizes Quickstep; signed explicitly uses negative counts as angstrom')
    parser.add_argument(f'--{prefix}length-unit', choices=CUBE_LENGTH_UNITS,
                        help='Explicit spatial unit assertion, not a conversion request')
    parser.add_argument(f'--{prefix}scalar-type', choices=SCALAR_TYPES, default=default,
                        help='Meaning assertion for otherwise unknown fields')
    parser.add_argument(f'--{prefix}scalar-unit', choices=SCALAR_UNITS, default=default,
                        help='Unit assertion for otherwise unknown scalar values')


# (Argument name, argparse options), shared by the three viewer-facing commands.
_VIEW_OPTIONS = (
    ('iso_style', dict(choices=ISO_STYLES, help='Initial isosurface style')),
    ('iso_opacity', dict(type=float, help='Smooth isosurface opacity')),
    ('cell', dict(help='Attach periodic cell and fixed atoms from a matching .inp/.restart/.extxyz')),
    ('boundary', dict(help='Fractional display box X0:X1,Y0:Y1,Z0:Z1')),
    ('view_axis', dict(choices=VIEW_AXES, help='Align the initial camera along this axis')),
    ('rot', dict(help='Screen-axis rotation in degrees: RX,RY,RZ')),
    ('zoom', dict(type=float, help='Multiply the fitted camera scale')),
    ('mode', dict(choices=DISPLAY_MODES, help='Initial display style')),
    ('width', dict(type=int, help='PNG width in pixels')),
    ('height', dict(type=int, help='PNG height in pixels')),
    ('supersample', dict(type=int, help='PNG supersampling factor (1, 2, or 4)')),
    ('transparent', dict(action='store_true', help='Export PNG with an alpha channel')),
    ('no_cell', dict(action='store_true', help='Hide the periodic cell wireframe')),
    ('no_axes', dict(action='store_true', help='Hide the orientation axes')),
)
_COLOR_OPTIONS = (
    ('colormap', dict(choices=COLORMAPS, help='Color-map palette for a mapped CUBE field')),
    ('color_range', dict(help='Fixed mapped color range MIN:MAX; excludes --color-symmetric')),
    ('color_symmetric', dict(action='store_true', help='Center the mapped color range at zero')),
    ('colorbar_label', dict(help='Custom title for the mapped color scale')),
    ('no_colorbar', dict(action='store_true', help='Hide the mapped color scale')),
)
_ISO_OPTIONS = (
    ('iso_sign', dict(choices=ISO_SIGNS, help='Initial isosurface lobe sign mode')),
    ('iso_palette', dict(choices=ISO_PALETTES, help='Palette for unmapped isosurface lobes')),
)
_NEGATIVE_VIEW_FLAGS = frozenset({'--boundary', '--rot', '--color-range'})


def _viewer_flag(name):
    return '--' + name.replace('_', '-')


def _add_view_options(parser, options):
    parser.add_argument('--viewer', help='Explicit cp2kkit-viewer executable path')
    parser.add_argument('--render-png', help='Render to a PNG file without opening a window')
    for name, kwargs in (*_VIEW_OPTIONS, *options):
        parser.add_argument(_viewer_flag(name), **kwargs)
    theme = parser.add_mutually_exclusive_group()
    theme.add_argument('--light', action='store_true', help='Use light theme')
    theme.add_argument('--dark', action='store_true', help='Use dark theme')


def build_parser():
    parser = argparse.ArgumentParser(prog="cp2kkit", description="CP2K toolkit: cp2kkit [STRUCTURE] opens the terminal main menu; subcommands support batch use")
    parser.add_argument("--version", action="version", version=f"cp2kkit {__version__}")
    parser.add_argument("--plain", action="store_true", help="Disable interactive styling (also honors NO_COLOR)")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("discover", help="List projects in one directory (no recursion)")
    scan.add_argument("path", nargs="?", default=".")
    scan.add_argument("-o", "--output")
    for name, help_text in (("parse", "Export parsed output as JSON or long-form CSV"),
                            ("report", "Report electronic/geometry convergence separately"),
                            ("plot", "Export PNG, matching CSV and provenance JSON")):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("path", nargs="?", default=".", help="CP2K output file or project directory")
        cmd.add_argument("--project", help="Select project name; multiple outputs still require a file path")
        cmd.add_argument("-o", "--output", required=name == "plot")
        if name == "parse":
            cmd.add_argument("--format", choices=["json", "csv"], default="json")
        elif name == "report":
            cmd.add_argument("--strict", action="store_true", help="Exit 7 if quality is not passed")
        else:
            cmd.add_argument("--kind", choices=["energy", "scf", "convergence"], default="energy")
    match = sub.add_parser('match-trajectory',
                           help='Associate explicit CP2K optimization steps with XYZ/extXYZ trajectory frames')
    match.add_argument('output_path', help='Explicit CP2K .out file')
    match.add_argument('trajectory_path', help='Explicit .xyz or .extxyz trajectory file')
    match.add_argument('--segment', type=int,
                       help='1-based CP2K output segment (required when output has multiple segments)')
    match.add_argument('--step', type=int, help='Explicit optimization step to verify, export, or view')
    match.add_argument('--energy-tol', type=float, default=DEFAULT_ENERGY_TOL_HARTREE,
                       help='Energy agreement tolerance [hartree] (default 1e-6)')
    match.add_argument('-o', '--output', help='Exclusive new JSON report file; default stdout')
    match.add_argument('--export-structure',
                       help='Optional exclusive output path for the verified matched single-frame structure (+ .json sidecar)')
    match.add_argument('--structure-format', choices=('extxyz', 'xyz'), default='extxyz')
    match.add_argument('--allow-cell-loss', action='store_true',
                       help='Explicitly allow plain XYZ to omit a known cell when using --export-structure')
    match.add_argument('--view', action='store_true',
                       help='Open ONLY the verified matched frame in cp2kkit-viewer; refuses ambiguous/mismatched frames')
    match.add_argument('--viewer', help='Explicit cp2kkit-viewer executable path (used with --view)')
    match.add_argument('--strict', action='store_true',
                       help='Exit 7 if trajectory match or target step verification does not pass')
    vibration = sub.add_parser('vibration', help='Observe a CP2K 2026.2 Cartesian normal-mode table')
    vibration.add_argument('path', help='Explicit CP2K output file')
    vibration.add_argument('--segment', type=int, help='1-based program segment')
    vibration.add_argument('--block', type=int, help='1-based normal-mode block within a segment')
    vibration.add_argument('--zero-threshold-cm-1', default='0', help='Nonnegative reporting threshold (default 0)')
    vibration.add_argument('--format', choices=('json', 'csv', 'viewer-scene'), default='json')
    vibration.add_argument('--geometry', help='Reference structure (XYZ/extXYZ/restart/POSCAR/GJF/CIF); required for --format viewer-scene or --view')
    vibration.add_argument('--frame', type=int, default=-1, help='XYZ frame index for --geometry (default -1, last frame)')
    vibration.add_argument('--fixed-atoms', type=parse_fixed_atoms, default='off',
                           help='Optional 1-based fixed-atom indices/ranges for --format viewer-scene or --view (e.g. 1-180)')
    vibration.add_argument('--view', action='store_true', help='Open parsed modes in the cp2kkit X11 viewer after reporting/exporting (requires --geometry)')
    vibration.add_argument('--viewer', help='Explicit cp2kkit-viewer executable path (used with --view)')
    vibration.add_argument('-o', '--output', help='Exclusive new file; default writes to stdout')
    vibration.add_argument('--strict', action='store_true', help='Exit 7 if textual checks do not pass')
    thermo = sub.add_parser('thermochemistry',
                            help='Compute built-in pure-Python RRHO/Grimme/Truhlar thermochemistry (default) or run local Shermo 2.6.2 (--shermo)')
    thermo.add_argument('path', help='CP2K vibrational output file')
    thermo.add_argument('--backend', choices=('builtin', 'shermo'), default=None,
                        help='Thermochemistry backend (default: shermo when --shermo is supplied, otherwise builtin)')
    thermo.add_argument('--shermo', default=None, help='Path to the trusted external Shermo 2.6.2 executable (selects shermo backend)')
    thermo.add_argument('--geometry', required=True, help='XYZ file containing the actual reference geometry')
    thermo.add_argument('--frame', type=int, required=True, help='Explicit zero-based XYZ frame')
    thermo.add_argument('--segment', type=int, help='1-based CP2K segment')
    thermo.add_argument('--block', type=int, help='1-based CP2K mode block')
    thermo.add_argument('--thermo-model', choices=('ideal-gas', 'vibrational-only'), default='ideal-gas',
                        help='Thermal model: ideal-gas (default) or vibrational-only (for surface partial-Hessian modes)')
    thermo.add_argument('--active-atoms', type=parse_fixed_atoms,
                        help='Required for vibrational-only: 1-based active Hessian atom indices/ranges in full XYZ (e.g. 181-183)')
    thermo.add_argument('--energy-output', help='Use electronic energy from this separate CP2K single-point output (required for vibrational-only)')
    thermo.add_argument('--energy-segment', type=int, help='1-based segment of --energy-output if ambiguous')
    masses = thermo.add_mutually_exclusive_group(required=True)
    masses.add_argument('--masses-amu', type=float, nargs='+', help='One mass [amu] per atom in XYZ order')
    masses.add_argument('--element-masses', nargs='+', metavar='EL=MASS',
                        help='Explicit per-element masses [amu] covering every XYZ element (e.g. Ga=69.723 O=15.9994 H=1.0079)')
    thermo.add_argument('--multiplicity', required=True, type=int, help='Spin multiplicity (ground-level degeneracy)')
    thermo.add_argument('--confirm-reference', action='store_true', required=True,
                        help='Assert the XYZ and electronic state match the vibration and any separate single point')
    thermo.add_argument('--temperature-k', type=float, default=298.15)
    thermo.add_argument('--pressure-atm', type=float, default=1.0)
    thermo.add_argument('--frequency-scale', type=float, default=1.0, help='Shared ZPE/U/S/CV factor (default 1)')
    thermo.add_argument('--scale-zpe', type=float, default=None, help='Built-in backend: override ZPE frequency scale factor')
    thermo.add_argument('--scale-heat', type=float, default=None, help='Built-in backend: override thermal U(T)-U(0) frequency scale factor')
    thermo.add_argument('--scale-s', type=float, default=None, help='Built-in backend: override entropy S(T) frequency scale factor')
    thermo.add_argument('--scale-cv', type=float, default=None, help='Built-in backend: override CV frequency scale factor')
    thermo.add_argument('--low-frequency', choices=('harmonic', 'grimme', 'truhlar'), default=None,
                        help='Low-frequency treatment (default: grimme for ideal-gas, harmonic for vibrational-only; truhlar requires builtin)')
    thermo.add_argument('--low-frequency-cutoff', type=float, default=None,
                        help='Built-in backend: quasi-harmonic cutoff omega0 [cm^-1] (default 100)')
    thermo.add_argument('--grimme-b-av', type=float, default=None,
                        help='Built-in backend: Grimme average molecular moment of inertia B_av [kg*m^2] (default 1e-44)')
    thermo.add_argument('--symmetry-number', type=int, default=None,
                        help='Built-in backend (ideal-gas): explicit rotational symmetry number sigma (default 1)')
    thermo.add_argument('--timeout', type=float, default=30, help='External Shermo timeout in seconds (default 30)')
    thermo.add_argument('-o', '--output', help='Exclusive new JSON file; default stdout')
    ir_cmd = sub.add_parser('ir-spectrum', help='Broaden observed CP2K IR intensities (Lorentzian/Gaussian) and optionally plot PNG')
    ir_cmd.add_argument('path', help='CP2K vibrational output file containing VIB|IR int (KM/Mole)')
    ir_cmd.add_argument('--segment', type=int, help='1-based CP2K segment')
    ir_cmd.add_argument('--block', type=int, help='1-based CP2K mode block')
    ir_cmd.add_argument('--lineshape', choices=('lorentzian', 'gaussian'), default='lorentzian')
    ir_cmd.add_argument('--fwhm', type=float, default=20.0, help='Full width at half maximum [cm^-1] (default 20)')
    ir_cmd.add_argument('--frequency-scale', type=float, default=1.0, help='Wavenumber scale factor (default 1)')
    ir_cmd.add_argument('--range', type=float, nargs=2, metavar=('XMIN', 'XMAX'), default=(400.0, 4000.0),
                        help='Wavenumber window [cm^-1] (default 400 4000)')
    ir_cmd.add_argument('--points', type=int, default=1801, help='Grid point count (default 1801)')
    ir_cmd.add_argument('--zero-threshold-cm-1', type=float, default=0.0, help='Exclude modes <= threshold [cm^-1]')
    ir_cmd.add_argument('--plot-png', action='store_true', help='Also render a Matplotlib PNG (requires optional cp2kkit[plot])')
    ir_cmd.add_argument('-o', '--output', help='Exclusive new output path (.csv, .json, or .png); omitted prints JSON metadata to stdout')
    shermo = sub.add_parser('shermo-read', help='Read existing supported Shermo 2.6.2 stdout (imode=0 or imode=1) without running it')
    shermo.add_argument('path')
    shermo.add_argument('-o', '--output', help='Exclusive new JSON file; default stdout')
    structure = sub.add_parser("export-structure", help="Read XYZ/restart/GJF/CIF/POSCAR; export with a provenance sidecar")
    structure.add_argument("path")
    structure.add_argument("-o", "--output", required=True)
    structure.add_argument("--format", choices=["extxyz", "xyz"], default="extxyz")
    structure.add_argument("--frame", type=int, default=-1, help="XYZ frame index, default last; negative indices allowed")
    structure.add_argument("--allow-cell-loss", action="store_true", help="Explicitly allow plain XYZ to omit a known cell")
    structure.add_argument("--view", action="store_true", help="Open the exported structure in the cp2kkit X11 viewer")
    structure.add_argument("--viewer", help="Explicit cp2kkit-viewer executable path (used with --view)")
    gen = sub.add_parser("generate-input", help="Generate a conservative GPW/GAPW/GFN-xTB CP2K input (optional provenance JSON)")
    gen.add_argument("path", nargs="?", help="XYZ/extXYZ/restart/GJF/CIF/POSCAR structure; prompted in TUI mode")
    gen.add_argument("-o", "--output", help="Input path; existing regular .inp may be replaced; required unless using TUI")
    gen.add_argument("--interactive", "--tui", action="store_true", help="Edit all CLI-seeded settings in one scrolling numbered menu")
    gen.add_argument("--plain", action="store_true", default=argparse.SUPPRESS, help="Disable interactive styling")
    gen.add_argument("--frame", type=int, default=-1)
    gen.add_argument("--view", action="store_true", help="Open the generated CP2K input in the cp2kkit X11 viewer after writing")
    gen.add_argument("--viewer", help="Explicit cp2kkit-viewer executable path (used with --view)")
    gen.add_argument("--write-json", action="store_true", help="Also write exclusive provenance JSON; default writes only input. Existing .inp may be replaced, JSON may not.")
    gen.add_argument("--project", help="Default: structure filename without its suffix")
    gen.add_argument("--run-type", type=str.upper, choices=RUN_TYPES, default="ENERGY")
    from .xtb import METHODS, parse_method
    gen.add_argument('--method', type=parse_method, choices=METHODS, default='DFT',
                     help='DFT or GFN1-xTB/GFN0-xTB/GFN2-xTB; independent of --functional')
    gen.add_argument('--tblite-available', action='store_true',
                     help='Assert target CP2K has tblite linked (required for GFN2); not detected')
    gen.add_argument('--xtb-accuracy', type=float, default=1.0,
                     help='CP2K 2026.2 GFN2 tblite accuracy factor: numerical setup; also native SCC convergence with diag, not OT EPS_SCF')
    gen.add_argument("--functional", type=parse_functional, choices=FUNCTIONALS, default="PBE",
                     help="XC profile including PBE0/HSE06/B3LYP/BHandHLYP/M06-2X/PBEh; aliases LDA/PADE, BP/BP86, MN15-L/MN15L, BEEF-vdW/BEEFVDW")
    gen.add_argument('--pbeh-fraction', type=float,
                     help='Required for PBEH: dimensionless HF fraction in (0, 1], not percent; no default')
    gen.add_argument('--hf-eps-schwarz', type=float, default=1e-6,
                     help='Direct HFX screening threshold, 0 < value < 1; default 1e-6 is not convergence evidence')
    gen.add_argument('--hf-memory', type=int, default=512,
                     help='Direct HFX MAX_MEMORY [MiB per MPI process], not total job memory; default 512')
    gen.add_argument('--hf-cutoff-radius', type=float,
                     help='Periodic global-hybrid truncation radius [angstrom]; default min(6, minimum face spacing/2.01)')
    from .ri_hfx import RI_BASIS_SIZES, RI_METRICS
    gen.add_argument('--ri-hfx', action='store_true',
                     help='PBE0/HSE06 Gamma RI-HFX at target 2026.2; checked ORB required; with ADMM only isolated PBE0 RKS OT ENERGY / metric HFX')
    gen.add_argument('--ri-basis-size', type=str.upper, choices=RI_BASIS_SIZES, default='MEDIUM',
                     help='AUTO_BASIS RI_HFX size (default MEDIUM); not an ADMM AUX_FIT selection')
    gen.add_argument('--ri-eps-filter', type=float, default=1e-9,
                     help='RI tensor filtering threshold (default 1e-9); requires --ri-hfx for nondefault values')
    gen.add_argument('--ri-metric', type=str.upper, choices=RI_METRICS, default='HFX',
                     help='RI operator (default HFX inherits exchange); TRUNCATED requires --ri-cutoff-radius')
    gen.add_argument('--ri-cutoff-radius', type=float,
                     help='Independent TRUNCATED RI metric radius [angstrom]; required explicitly, no automatic radius')
    gen.add_argument('--ri-memory-cut', type=int, default=3,
                     help='RI tensor batching factor (positive integer, default 3), not a memory cap')
    gen.add_argument('--admm', action='store_true', help='PBE0/HSE06 only: enable checked AUX_FIT exchange approximation (target 2026.2)')
    from .admm import ADMM_VARIANTS
    gen.add_argument('--admm-variant', type=str.upper, choices=ADMM_VARIANTS,
                     default='BASIS_PROJECTION', help='Explicit variant, requires --admm; ADMMS: isolated PBE0 RKS OT ENERGY only, no CDD')
    gen.add_argument('--admm-purification', type=str.upper, choices=('MO_DIAG', 'NONE'),
                     help='Auto: BASIS_PROJECTION OT MO_DIAG / diagonalization NONE; ADMMS NONE (MO_DIAG rejected)')
    gen.add_argument('--aux-basis', type=parse_auxiliary_basis, default=DEFAULT_AUXILIARY_BASIS,
                     help='Independent AUX_FIT stable ID: admm-dz/admm-dzp/admm-tzp/admm-tz2p; default admm-dzp, active only with --admm')
    gen.add_argument('--aux-basis-file', dest='aux_basis_files', action='append', default=[],
                     help='Explicit AUX_FIT Gaussian library; repeat for sources; no catalog-only fallback')
    gen.add_argument("--basis", type=parse_basis, default=DEFAULT_BASIS,
                     help="Stable ORB ID or legacy family name; numbers are interactive-only")
    gen.add_argument("--gapw-profile", choices=("auto", "native"), default="auto",
                     help="AE auto/native names retained for compatibility; both default to explicit OT IRAC. GAPW tolerances/atomic grids stay native.")
    gen.add_argument("--basis-file", dest="basis_files", action="append", default=[], help="Explicit basis library; repeat to provide sources, differing duplicate aliases are rejected")
    gen.add_argument("--potential-file", dest="potential_files", action="append", default=[], help="Explicit potential library; repeat to provide sources, no implicit merge")
    gen.add_argument("--custom-basis-file", help="Selection custom-orbital/900: literal ORB library path")
    gen.add_argument("--custom-basis-name", help="Selection custom-orbital/900: exact real alias, not a rename template")
    gen.add_argument("--custom-potential-file", help="Optional custom potential library (also provide its name)")
    gen.add_argument("--custom-potential-name", help="Exact custom potential alias; q is checked from occupations")
    gen.add_argument('--basis-overrides', type=parse_basis_overrides, default=(),
                     help='Target 2026.2: Element=basis entries separated by semicolons; explicit mixed basis, off clears')
    gen.add_argument('--allow-pbe-potential', action='store_true',
                     help='Explicitly approve GTH-PBE approximation where the requested functional has no matched potential')
    gen.add_argument('--libxc-available', action='store_true',
                     help='User assertion that target CP2K was built with Libxc, required for Libxc profiles; not detected')
    gen.add_argument("--dispersion", choices=["none", "d3", "d3bj"], default="none",
                     help="Additional pair correction; B97M-rV/BEEF-vdW always retain required nonlocal correlation")
    gen.add_argument("--charge", type=int, default=0)
    gen.add_argument("--multiplicity", type=int, default=None,
                     help='Default auto: even electron count -> 1, odd -> 2; explicit values override')
    gen.add_argument("--periodic", type=str.upper, choices=PERIODICITIES,
                     help="Default: source PBC; plain XYZ requires explicit selection")
    gen.add_argument("--poisson-solver", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*POISSON_SOLVERS, None), metavar="{auto,PERIODIC,ANALYTIC,MT,WAVELET}",
                     help="Explicit CP2K POISSON_SOLVER (default auto: PERIODIC for XYZ, WAVELET for NONE, ANALYTIC for 1D/2D; MT for isolated vibration)")
    gen.add_argument("--cell", type=float, nargs=3, metavar=("A", "B", "C"), help="Override orthorhombic lengths (angstrom)")
    gen.add_argument("--vacuum", type=float, default=5.0, help="Padding on each side for an automatically built isolated box (angstrom)")
    gen.add_argument("--scf", choices=["ot", "diag"], default="ot")
    gen.add_argument("--cutoff", type=float, default=400.0, help="Ry")
    gen.add_argument("--rel-cutoff", type=float, default=55.0, help="Ry")
    gen.add_argument("--eps-scf", type=float, help="Auto: 1e-8 for vibration, 1e-6 otherwise; vibration requires <=1e-8")
    gen.add_argument("--eps-default", type=float, help="QS EPS_DEFAULT (auto: 1e-10 ENERGY, 1e-12 OPT, 1e-14 VIB)")
    gen.add_argument("--vibration-displacement-bohr", type=float,
                     help="VIBRATIONAL_ANALYSIS finite-difference DX [bohr], finite and >0; auto: 0.01")
    gen.add_argument("--max-scf", type=int, help="Default: OT inner 25; diagonalization 128")
    gen.add_argument("--ot-algorithm", type=str.upper, choices=("IRAC", "STRICT"),
                     help="OT only: always emitted; default IRAC for every AE basis, STRICT for PP; explicit choice overrides")
    gen.add_argument("--outer-scf", action=argparse.BooleanOptionalAction, default=True,
                     help="Enable/disable &OUTER_SCF for OT (default on)")
    gen.add_argument("--max-outer-scf", type=int, default=20, help="OT outer SCF limit")
    from .scf_settings import MIXING_METHODS, SMEARING_METHODS
    gen.add_argument("--mixing-method", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*MIXING_METHODS, None), metavar="{" + ",".join(MIXING_METHODS) + "}",
                     help="Diagonalization density-mixing method (default BROYDEN_MIXING; NEW_PULAY_MIXING requires target 2026.2)")
    gen.add_argument("--mixing-alpha", type=float, help="Density-mixing ALPHA in (0, 1] (diag only; default 0.4)")
    gen.add_argument("--mixing-beta", type=float, help="Density-mixing Kerker damping BETA [bohr^-1] (diag only)")
    gen.add_argument("--mixing-nbuffer", type=int, help="Density-mixing history length NBUFFER/NBROYDEN (diag only)")
    gen.add_argument("--mixing-qk", type=float, help="NEW_PULAY_MIXING QK [bohr^-1] (target 2026.2)")
    gen.add_argument("--mixing-qkappa", type=float, help="NEW_PULAY_MIXING QKAPPA [bohr^-1] (target 2026.2)")
    gen.add_argument("--mixing-qm", type=float, help="NEW_PULAY_MIXING QM [bohr^-1] (target 2026.2)")
    gen.add_argument("--kpoints", type=int, nargs=3, default=(1, 1, 1), metavar=("NX", "NY", "NZ"))
    gen.add_argument("--smearing", type=float, help="Fermi-Dirac electronic temperature (K); requires diag")
    gen.add_argument("--smearing-method", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*SMEARING_METHODS, None), metavar="{" + ",".join(SMEARING_METHODS) + "}",
                     help="Smearing distribution (FERMI_DIRAC uses --smearing [K]; GAUSSIAN/METHFESSEL_PAXTON/MARZARI_VANDERBILT use --smearing-sigma [eV])")
    gen.add_argument("--smearing-sigma", type=float,
                     help="Smearing width SIGMA [eV] for GAUSSIAN, METHFESSEL_PAXTON, or MARZARI_VANDERBILT (target 2026.2; requires diag)")
    gen.add_argument("--added-mos", type=int, help="Auto: max(30, NINT(atom_count/2)) with diag+smearing, otherwise 0")
    from .restart_settings import SCF_GUESS_CHOICES
    gen.add_argument("--wfn-restart-write", action=argparse.BooleanOptionalAction, default=True,
                     help="Enable/disable SCF/PRINT/RESTART wavefunction writing (default on)")
    gen.add_argument("--wfn-restart-backup-copies", type=int, default=0,
                     help="SCF/PRINT/RESTART BACKUP_COPIES (>=0, default 0)")
    gen.add_argument("--motion-restart-write", action=argparse.BooleanOptionalAction, default=True,
                     help="Enable/disable MOTION/PRINT/RESTART writing for optimization tasks (default on)")
    gen.add_argument("--motion-restart-backup-copies", type=int, default=0,
                     help="MOTION/PRINT/RESTART BACKUP_COPIES (>=0, default 0)")
    gen.add_argument("--scf-guess", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*SCF_GUESS_CHOICES, None), metavar="{" + ",".join(SCF_GUESS_CHOICES) + "}",
                     help="Explicit SCF_GUESS (ATOMIC/RESTART/MOPAC/CORE/RANDOM); default omits SCF_GUESS")
    gen.add_argument("--wfn-restart-file",
                     help="Explicit WFN_RESTART_FILE_NAME (requires --scf-guess RESTART; never opened or modified by cp2kkit)")
    gen.add_argument("--optimizer", type=str.upper, choices=["BFGS", "LBFGS", "CG"], default="BFGS")
    gen.add_argument("--density-difference", action="store_true", help="ENERGY GPW: exclusive whole/A/B density-input bundle and atom map")
    gen.add_argument("--fragment-a-indices", type=parse_fixed_atoms, default="off", help="1-based whole-system indices/ranges; B is the complement")
    gen.add_argument("--fragment-a-charge", type=int)
    gen.add_argument("--fragment-a-multiplicity", type=int)
    gen.add_argument("--fragment-b-charge", type=int)
    gen.add_argument("--fragment-b-multiplicity", type=int)
    gen.add_argument("--fixed-atoms", type=parse_fixed_atoms, default="off",
                     help="Optimization or periodic partial-Hessian vibration: 1-based atoms/ranges, e.g. 1,3-5; off/0 clears; fractional XYZ. DFT target 2026.2; xTB checked targets 2024.2-2026.2")
    gen.add_argument("--trust-radius", type=float, default=0.2, help="Angstrom; BFGS/LBFGS optimization only")
    gen.add_argument("--trajectory-format", type=str.upper, choices=TRAJECTORY_FORMATS, default="XYZ",
                     help="Optimization position trajectory; EXTXYZ requires target 2026.2 for DFT, >=2026.1 for xTB")
    gen.add_argument("--max-iter", type=int, default=400)
    gen.add_argument("--pressure", type=float, default=1.01325, help="CELL_OPT external pressure (bar)")
    gen.add_argument('--dft-plus-u', type=parse_dft_plus_u, default=(),
                     help='CP2K 2026.2: Element:L:Ueff_eV entries separated by semicolons; off disables')
    gen.add_argument('--magnetism', type=parse_magnetism,
                     help='CP2K 2026.2: uks or Element=moment; @atom=moment (1-based), e.g. Fe=4; @2=-4; auto restores multiplicity-based UKS')
    gen.add_argument("--data-dir", help="Verify BASIS_MOLOPT/GTH_POTENTIALS and record hashes; also needs dftd3.dat for D3")
    gen.add_argument("--cp2k-version", choices=CP2K_VERSIONS, default="2026.2", help="Target syntax profile; not runtime certification")
    gen.add_argument("--electron-density", action="store_true", help="Print GPW valence density cube (UKS also prints spin density)")
    gen.add_argument("--spin-density", action="store_true", help="Require UKS and enable density cubes, including alpha-minus-beta spin density")
    gen.add_argument("--hartree-potential", action="store_true", help="2026.2 GPW Gamma: native electron+ion potential CUBE (opposite sign to physical ESP)")
    gen.add_argument("--mo-cubes", action="store_true", help="2026.2 GPW Gamma: frontier-orbital amplitude CUBEs; no smearing")
    gen.add_argument("--mo-nhomo", type=int, default=1, help="Occupied orbitals per spin, counted back from HOMO (default 1; >=0)")
    gen.add_argument("--mo-nlumo", type=int, default=1, help="Virtual orbitals per spin from LUMO (default 1; >=0); diag requires enough --added-mos")
    gen.add_argument("--cube-stride", type=int, nargs=3, metavar=("NX", "NY", "NZ"), help="Shared positive CUBE grid increments; effective default 1 1 1 with any CUBE output; not a convergence guarantee")
    from .population import HIRSHFELD_REFERENCE_CHARGES, HIRSHFELD_SHAPE_FUNCTIONS, VORONOI_RADII_CHOICES
    gen.add_argument("--mulliken", action="store_true", help="Enable FORCE_EVAL/DFT/PRINT/MULLIKEN population analysis")
    gen.add_argument("--lowdin", action="store_true", help="Enable FORCE_EVAL/DFT/PRINT/LOWDIN population analysis")
    gen.add_argument("--hirshfeld", action="store_true", help="Enable FORCE_EVAL/DFT/PRINT/HIRSHFELD charges")
    gen.add_argument("--hirshfeld-self-consistent", action="store_true",
                     help="Enable HIRSHFELD/SELF_CONSISTENT (CP2K full-shape scaling, not original Hirshfeld-I; requires --hirshfeld)")
    gen.add_argument("--hirshfeld-shape-function", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*HIRSHFELD_SHAPE_FUNCTIONS, None), metavar="{" + ",".join(HIRSHFELD_SHAPE_FUNCTIONS) + "}",
                     help="HIRSHFELD SHAPE_FUNCTION (auto: GAUSSIAN; or DENSITY)")
    gen.add_argument("--hirshfeld-reference-charge", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*HIRSHFELD_REFERENCE_CHARGES, None), metavar="{" + ",".join(HIRSHFELD_REFERENCE_CHARGES) + "}",
                     help="HIRSHFELD REFERENCE_CHARGE (auto: ATOMIC; or MULLIKEN)")
    gen.add_argument("--voronoi", action="store_true",
                     help="2026.2 LibVori: enable FORCE_EVAL/DFT/PRINT/VORONOI (writes *.voronoi; requires --libvori-available)")
    gen.add_argument("--voronoi-radii", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*VORONOI_RADII_CHOICES, None), metavar="{" + ",".join(VORONOI_RADII_CHOICES) + "}",
                     help="VORONOI_RADII convention (auto: VDW; UNITY/VDW/COVALENT)")
    gen.add_argument("--libvori-available", action="store_true",
                     help="Explicitly confirm target CP2K build includes LibVori (never probed)")
    from .electronic_structure import (
        BAND_UNITS,
        DOS_BROADEN_TYPES,
        DOS_CURVE_UNITS,
        DOS_CURVE_ZEROS,
        parse_band_kpoint_sets,
    )
    gen.add_argument("--dos", action="store_true", help="CP2K 2026.2: enable FORCE_EVAL/DFT/PRINT/DOS")
    gen.add_argument("--dos-delta-e", type=float, help="DOS DELTA_E energy grid spacing [hartree]")
    gen.add_argument("--dos-nlumo", type=int, help="DOS NLUMO unoccupied orbitals (-1=all, >=0)")
    gen.add_argument("--dos-ndigits", type=int, help="DOS NDIGITS output precision (1..16)")
    gen.add_argument("--dos-curve", action="store_true", help="CP2K 2026.2: enable broadened &DOS/&CURVE output")
    gen.add_argument("--dos-curve-unit", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*DOS_CURVE_UNITS, None), metavar="{" + ",".join(DOS_CURVE_UNITS) + "}",
                     help="DOS &CURVE ENERGY_UNIT (EV/HARTREE)")
    gen.add_argument("--dos-curve-zero", type=str.upper, choices=DOS_CURVE_ZEROS,
                     help="DOS &CURVE ENERGY_ZERO (AUTO/ABSOLUTE/FERMI/HOCO)")
    gen.add_argument("--dos-broaden-type", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*DOS_BROADEN_TYPES, None), metavar="{" + ",".join(DOS_BROADEN_TYPES) + "}",
                     help="DOS &CURVE broadening function (GAUSSIAN/LORENTZIAN/PSEUDO_VOIGT)")
    gen.add_argument("--dos-broaden-width-ev", type=float, help="DOS &CURVE broadening FWHM [eV]")
    gen.add_argument("--dos-voigt-mixing", type=float, help="DOS &CURVE Lorentzian fraction in [0, 1] (PSEUDO_VOIGT only)")
    gen.add_argument("--pdos", action="store_true", help="CP2K 2026.2: enable kind-resolved &DOS/&PDOS (k-points require --dos-curve)")
    gen.add_argument("--pdos-components", action="store_true", help="Print angular-momentum components (px/py/pz, d-2..d+2)")
    gen.add_argument("--ldos-atoms", type=parse_fixed_atoms, default="off",
                     help="Local DOS atom indices/ranges (1,3-5; off clears)")
    gen.add_argument("--band-structure", action="store_true",
                     help="CP2K 2026.2: enable &PRINT/&BAND_STRUCTURE (requires periodic cell, --scf diag, and --band-path)")
    gen.add_argument("--band-path", "--band-kpoint-sets", dest="band_kpoint_sets",
                     type=parse_band_kpoint_sets, default=(),
                     help="High-symmetry k-path(s): LABEL:kx,ky,kz;... (use '|' between disconnected &KPOINT_SET blocks)")
    gen.add_argument("--band-npoints", type=int, default=20, help="Interpolated k-points per band segment (>=1, default 20)")
    gen.add_argument("--band-units", type=str.upper, choices=BAND_UNITS, default="B_VECTOR",
                     help="Band special-point coordinate units (default B_VECTOR)")
    gen.add_argument("--band-added-mos", type=int, default=0, help="BAND_STRUCTURE ADDED_MOS unoccupied bands (>=0)")
    gen.add_argument("--band-file-name", help="BAND_STRUCTURE FILE_NAME basename (default <project>.bs)")
    from .surface_settings import CENTER_MODES, DIPOLE_DIRECTIONS, WORK_FUNCTION_AXES
    gen.add_argument("--center-coordinates", type=str.lower, choices=CENTER_MODES, default="off",
                     help="Explicit centering policy (213): off, cp2k (&TOPOLOGY/&CENTER_COORDINATES), or slab-x/y/z")
    gen.add_argument("--center-point", type=float, nargs=3, metavar=("X", "Y", "Z"),
                     help="Explicit CENTER_POINT [angstrom] for --center-coordinates cp2k")
    gen.add_argument("--surface-dipole-correction", action="store_true",
                     help="CP2K 2026.2: enable Bengtsson SURFACE_DIPOLE_CORRECTION (920; requires PERIODIC XYZ + PERIODIC Poisson)")
    gen.add_argument("--surf-dip-dir", type=str.upper, choices=DIPOLE_DIRECTIONS, default="Z",
                     help="Surface dipole normal axis (X/Y/Z; default Z)")
    gen.add_argument("--surf-dip-pos", type=float,
                     help="Surface dipole plane position [angstrom] (-1.0 auto minimum density)")
    gen.add_argument("--surf-dip-switch", action="store_true",
                     help="Experimental SURF_DIP_SWITCH fallback during SCF")
    gen.add_argument("--work-function", action="store_true",
                     help="CP2K 2026.2 slab work-function prep (612): enables V_HARTREE_CUBE and validates slab orthogonality")
    gen.add_argument("--work-function-axis", type=str.lower, choices=WORK_FUNCTION_AXES, default="z",
                     help="Work-function slab normal axis (x/y/z; default z)")
    from .electrochem_settings import PCC_PARALLEL_PLANES, SCCS_DERIVATIVE_METHODS, SCCS_METHODS
    gen.add_argument("--sccs", action="store_true",
                     help="CP2K 2026.2: enable &DFT/&SCCS implicit solvation (901)")
    gen.add_argument("--sccs-method", type=str.upper, choices=SCCS_METHODS, default="ANDREUSSI",
                     help="SCCS smoothing method (ANDREUSSI or 3D-periodic SAA_ANDREUSSI)")
    gen.add_argument("--sccs-dielectric", type=float, default=78.36,
                     help="SCCS RELATIVE_PERMITTIVITY (>=1.0; default 78.36 water)")
    gen.add_argument("--sccs-rho-min", type=float, help="SCCS RHO_MIN smoothing lower density (auto 0.0001)")
    gen.add_argument("--sccs-rho-max", type=float, help="SCCS RHO_MAX smoothing upper density (auto 0.0035)")
    gen.add_argument("--sccs-r-solv", type=float, help="SAA_ANDREUSSI R_SOLV solvent radius [bohr] (auto 2.6)")
    gen.add_argument("--sccs-f0", type=float, help="SAA_ANDREUSSI filled-fraction threshold F0 in (0, 1) (auto 0.65)")
    gen.add_argument("--sccs-gamma", type=float, help="SCCS cavitation surface tension GAMMA [mN/m]")
    gen.add_argument("--sccs-alpha", type=float, help="SCCS repulsion parameter ALPHA [mN/m]")
    gen.add_argument("--sccs-beta", type=float, help="SCCS dispersion parameter BETA [GPa]")
    gen.add_argument("--sccs-derivative-method", type=lambda v: None if v.lower() == "auto" else v.upper(),
                     choices=(*SCCS_DERIVATIVE_METHODS, None), metavar="{" + ",".join(SCCS_DERIVATIVE_METHODS) + "}",
                     help="SCCS real-space derivative method (FFT/CD3/CD5/CD7)")
    gen.add_argument("--sccs-eps-sccs", type=float, help="SCCS polarization convergence tolerance EPS_SCCS")
    gen.add_argument("--sccs-eps-scf", type=float, help="SCCS activation SCF threshold EPS_SCF")
    gen.add_argument("--sccs-max-iter", type=int, help="SCCS maximum polarization iterations MAX_ITER")
    gen.add_argument("--sccs-mixing", type=float, help="SCCS polarization mixing parameter in (0, 1]")
    gen.add_argument("--gce", action="store_true",
                     help="CP2K 2026.2: enable GC-SCF (&SCF/&GCE + &PLANAR_COUNTER_CHARGE; requires XYZ, diag, FERMI_DIRAC smearing)")
    gen.add_argument("--gce-target-workfunction-ev", type=float,
                     help="Explicit GC-SCF TARGET_WORKFUNCTION [eV] (required with --gce)")
    gen.add_argument("--gce-mixing-coef", type=float, default=0.3,
                     help="GC-SCF MIXING_COEF in (0, 1] (default 0.3)")
    gen.add_argument("--pcc-parallel-plane", type=str.upper, choices=PCC_PARALLEL_PLANES, default="XY",
                     help="PLANAR_COUNTER_CHARGE PARALLEL_PLANE (XY/YZ/XZ; default XY)")
    gen.add_argument("--pcc-dist-edge-angstrom", type=float, default=1.0,
                     help="PLANAR_COUNTER_CHARGE DIST_EDGE [angstrom] (default 1.0)")
    gen.add_argument("--pcc-gau-c-angstrom", type=float, default=0.1,
                     help="PLANAR_COUNTER_CHARGE GAU_C Gaussian spread [angstrom] (default 0.1)")

    from .dos_results import DOS_ENERGY_ZEROS, DOS_LINESHAPES
    dos_cmd = sub.add_parser("dos", help="Parse and broaden CP2K .pdos/.dos/.bs electronic DOS (optional PNG)")
    dos_cmd.add_argument("paths", nargs="+", help="One or more CP2K .pdos, .dos, curve, or .bs files")
    dos_cmd.add_argument("--lineshape", type=str.lower, choices=DOS_LINESHAPES, default="gaussian")
    dos_cmd.add_argument("--fwhm-ev", type=float, default=0.1, help="Broadening FWHM [eV] (default 0.1)")
    dos_cmd.add_argument("--voigt-mixing", type=float, default=0.5, help="Pseudo-Voigt Lorentzian fraction in [0, 1]")
    dos_cmd.add_argument("--energy-zero", type=str.lower, choices=DOS_ENERGY_ZEROS, default="auto",
                         help="Energy reference (auto/fermi/hoco/absolute)")
    dos_cmd.add_argument("--e-min", type=float, help="Lower energy bound [eV]")
    dos_cmd.add_argument("--e-max", type=float, help="Upper energy bound [eV]")
    dos_cmd.add_argument("--points", type=int, default=1001, help="Grid points in [2, 50001] (default 1001)")
    dos_cmd.add_argument("--occ-threshold", type=float, default=0.5, help="Occupied/unoccupied threshold (default 0.5)")
    dos_cmd.add_argument("--fermi-energy", type=float, help="Explicit Fermi energy override [eV]")
    dos_cmd.add_argument("--plot-png", action="store_true", help="Also render Matplotlib PNG (requires cp2kkit[plot])")
    dos_cmd.add_argument("-o", "--output", help="Exclusive output path (.csv, .json, or .png); omitted prints JSON metadata to stdout")

    from .band_results import BAND_ENERGY_ZEROS
    bs_cmd = sub.add_parser("band-structure", help="Parse CP2K .bs band structure (VBM/CBM, direct/indirect gap, optional PNG)")
    bs_cmd.add_argument("path", help="CP2K .bs band-structure file")
    bs_cmd.add_argument("--structure", help="Optional structure file for true Cartesian reciprocal k-path distance [angstrom^-1]")
    bs_cmd.add_argument("--frame", type=int, default=-1, help="Frame index for --structure (default -1)")
    bs_cmd.add_argument("--occ-threshold", type=float, default=0.5, help="Occupied/unoccupied threshold (default 0.5)")
    bs_cmd.add_argument("--energy-zero", type=str.lower, choices=BAND_ENERGY_ZEROS, default="auto",
                        help="Energy reference (auto/vbm/fermi/absolute)")
    bs_cmd.add_argument("--fermi-energy", type=float, help="Explicit Fermi energy [eV]")
    bs_cmd.add_argument("--output-file", help="Optional CP2K .out/.pdos file to read E(Fermi)")
    bs_cmd.add_argument("--segment", type=int, help="1-based output segment for --output-file")
    bs_cmd.add_argument("--e-min", type=float, help="Plot lower y-axis bound [eV]")
    bs_cmd.add_argument("--e-max", type=float, help="Plot upper y-axis bound [eV]")
    bs_cmd.add_argument("--plot-png", action="store_true", help="Also render Matplotlib PNG (requires cp2kkit[plot])")
    bs_cmd.add_argument("-o", "--output", help="Exclusive output path (.csv, .json, or .png); omitted prints JSON metadata to stdout")

    from .workfunction import WF_CONVENTIONS
    wf_cmd = sub.add_parser("work-function", help="Compute slab work function from CP2K v_hartree CUBE + Fermi energy")
    wf_cmd.add_argument("path", help="CP2K v_hartree .cube file")
    wf_cmd.add_argument("--axis", choices=("x", "y", "z"), default="z", help="Native CUBE grid axis normal to slab (default z)")
    wf_cmd.add_argument("--potential-convention", choices=WF_CONVENTIONS, default="auto",
                        help="Potential sign convention (auto/cp2k-v-hartree/electron-potential)")
    wf_cmd.add_argument("--output-file", help="CP2K .out/.log or .pdos file providing Fermi energy (and optional slab dipole)")
    wf_cmd.add_argument("--segment", type=int, help="1-based output segment for --output-file")
    wf_cmd.add_argument("--fermi-energy", type=float, help="Explicit Fermi energy (alternative to --output-file)")
    wf_cmd.add_argument("--fermi-unit", choices=("hartree", "eV"), default="hartree", help="Unit for --fermi-energy (default hartree)")
    wf_cmd.add_argument("--vacuum-window", type=float, nargs=2, metavar=("LOW", "HIGH"),
                        help="Explicit vacuum window [angstrom] along selected axis")
    wf_cmd.add_argument("--dipole-correction", action=argparse.BooleanOptionalAction, default=None,
                        help="Force or disable dual-plateau dipole-step splitting (default auto-detect)")
    wf_cmd.add_argument("--slab-margin", type=float, default=2.5,
                        help="Exclusion margin [angstrom] from slab atoms during automatic vacuum detection (default 2.5)")
    _add_cube_options(wf_cmd)
    wf_cmd.add_argument("--plot-png", action="store_true", help="Also render Matplotlib PNG (requires cp2kkit[plot])")
    wf_cmd.add_argument("-o", "--output", help="Exclusive output path (.csv, .json, or .png); omitted prints JSON metadata to stdout")
    from .population_results import POPULATION_METHODS
    pop_cmd = sub.add_parser("populations", help="Parse CP2K Mulliken/Lowdin/Hirshfeld (.out) or LibVori (.voronoi) tables")
    pop_cmd.add_argument("path", help="CP2K .out/.log or LibVori .voronoi file")
    pop_cmd.add_argument("--method", type=str.lower, choices=POPULATION_METHODS,
                         help="Filter to one population method")
    pop_cmd.add_argument("--segment", type=int, help="1-based program segment index")
    pop_cmd.add_argument("--last", action="store_true", dest="last_only",
                         help="Keep only the final occurrence per (segment, method), useful for optimization outputs")
    pop_cmd.add_argument("--format", choices=["json", "csv"], default="json")
    pop_cmd.add_argument("--strict", action="store_true", help="Exit 7 if any parsed population table is incomplete")
    pop_cmd.add_argument("-o", "--output", help="Write to a new file instead of stdout")
    cube_help = {
        'cube-check': 'Validate scalar CUBE and report grid/integrals',
        'cube-diff': 'Subtract aligned fragment densities from the first CUBE; no registration/interpolation',
        'cube-planar': 'Native-grid plane averages and cumulative electron integrals; CSV plus provenance JSON',
    }
    for name, help_text in cube_help.items():
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("paths" if name == "cube-diff" else "path", nargs="+" if name == "cube-diff" else None)
        cmd.add_argument("-o", "--output", required=name != "cube-check")
        if name == 'cube-planar':
            cmd.add_argument('--axis', choices=('x', 'y', 'z'), default='z',
                             help='Native CUBE grid index normal to averaging planes (default z); not necessarily Cartesian')
        _add_cube_options(cmd)
        if name == "cube-diff":
            cmd.add_argument("--input-length-units", nargs="+", choices=["bohr", "angstrom"], help="Per-file spatial assertions, in input order")
            cmd.add_argument("--input-scalar-units", nargs="+", choices=SCALAR_UNITS, help="Per-file scalar assertions, in input order")
            cmd.add_argument("--grid-atol", type=float, default=1e-6, help="Componentwise absolute grid tolerance (bohr)")
            cmd.add_argument("--grid-rtol", type=float, default=0.0, help="Dimensionless relative grid tolerance")
            cmd.add_argument("--integral-atol", type=float, default=1e-3, help="Nonzero integral warning threshold (electrons); no correction")
        if name in ("cube-check", "cube-diff"):
            cmd.add_argument("--view", action="store_true", help="Open the CUBE result in the cp2kkit X11 viewer")
            cmd.add_argument("--viewer", help="Explicit cp2kkit-viewer executable path (used with --view)")
        if name == "cube-check":
            cmd.add_argument("--color-cube", help="Optional second CUBE to color-map onto the isosurface (requires --view)")
            cmd.add_argument("--flip-color-sign", action="store_true", help="Negate --color-cube values, e.g. CP2K V_HARTREE_CUBE -> ESP (requires --view)")
            cmd.add_argument("--colormap", choices=COLORMAPS, help="Viewer color-map palette (requires --view)")
    mo = sub.add_parser('cube-mo', help='Analyze signed molecular orbital CUBEs')
    mo.add_argument('paths', nargs='+')
    mo.add_argument('--iso', type=float, help='Explicit positive orbital amplitude threshold (bohr^(-3/2)); '
                                              'viewer default depends on --iso-sign')
    mo.add_argument('--enclose-fraction', type=float, help='Target probability fraction for the recommended isovalue')
    mo.add_argument('--norm-atol', type=float, default=0.02, help='Absolute tolerance for sampled normalization')
    mo.add_argument('--write-density-cube', help='Write a new squared orbital amplitude CUBE and provenance JSON')
    mo.add_argument('--render-dir', help='Render one new PNG per input stem in this directory')
    esp = sub.add_parser('cube-esp', help='Analyze electrostatic potential and optional density isosurface')
    esp.add_argument('path')
    esp.add_argument('--potential-convention', choices=INPUT_CONVENTIONS, default='auto')
    esp.add_argument('--output-convention', choices=('physical-esp', 'electron-potential'), default='physical-esp')
    esp.add_argument('--esp-unit', help='Converted report and derived CUBE unit (au, eV, or kcal/mol)')
    esp.add_argument('--density-cube', help='Electron-density CUBE on the same sampling grid')
    _add_cube_options(esp, 'density-', default=None)
    esp.add_argument('--density-iso', type=float, default=0.001, help='Density isovalue in e/bohr^3')
    esp.add_argument('--grid-atol', type=float, default=1e-6, help='Absolute grid tolerance in bohr')
    esp.add_argument('--grid-rtol', type=float, default=0.0, help='Dimensionless relative grid tolerance')
    esp.add_argument('--write-esp-cube',
                     help='Write a converted CUBE and provenance JSON; also use it as the viewer potential field')
    for cmd, options in ((mo, _ISO_OPTIONS), (esp, _COLOR_OPTIONS)):
        _add_cube_options(cmd)
        cmd.add_argument('-o', '--output', help='Write the report to a new JSON file instead of stdout')
        cmd.add_argument('--planar-csv', help='Write new planar profile CSV and provenance JSON')
        cmd.add_argument('--axis', choices=('x', 'y', 'z'), default='z', help='Native grid index normal to averaging planes')
        cmd.add_argument('--view', action='store_true', help='Open the analyzed CUBE in the X11 viewer')
        _add_view_options(cmd, options)

    view_cmd = sub.add_parser('view', help='Open a structure, CUBE, Molden, or viewer scene; optionally render headless')
    view_cmd.add_argument("path", nargs="?", help="Optional file (.inp/.restart/POSCAR/.gjf/.cif/.pdb/.xyz/.extxyz/.mol/.cube/.json); omitted opens synthetic demo")
    _add_view_options(view_cmd, (*_ISO_OPTIONS, *_COLOR_OPTIONS))
    view_cmd.add_argument('--overwrite', action='store_true', help='Allow the viewer to replace a regular PNG output file')
    view_cmd.add_argument('--frame', type=int, help='One-based trajectory frame')
    view_cmd.add_argument('--mode-index', type=int, help='One-based vibration mode position')
    view_cmd.add_argument('--phase', type=float, help='Starting vibration phase in degrees')
    view_cmd.add_argument("--cube", help="Attach a matching .cube volumetric field")
    view_cmd.add_argument("--cube-length-unit", choices=CUBE_LENGTH_UNITS, help="Explicit length unit of the primary CUBE")
    view_cmd.add_argument("--color-cube", help="Color-map a second .cube scalar field (e.g. v_hartree) onto the isosurface")
    view_cmd.add_argument("--flip-color-sign", action="store_true", help="Explicitly negate --color-cube values (CP2K V_HARTREE_CUBE has opposite sign to ESP)")
    view_cmd.add_argument("--iso", type=float, help="Initial positive isosurface level")
    view_cmd.add_argument("--no-iso", action="store_true", help="Hide the isosurface on startup")
    view_cmd.add_argument("--no-spins", action="store_true", help="Hide collinear magnetic-moment arrows")
    view_cmd.add_argument("--bond-scale", type=float, help="Covalent-radius sum multiplier (0.2..2.5)")
    view_cmd.add_argument("--bond-pair", action="append", default=[], help="Explicit bond range EL1-EL2=MIN:MAX in angstrom (repeatable)")
    view_cmd.add_argument("--no-bond", action="append", default=[], help="Suppress bonds between EL1-EL2 (repeatable)")
    view_cmd.add_argument("--fixed", help="1-based inclusive fixed-atom indices/ranges (e.g. 1-180)")
    view_cmd.add_argument("--hide-fixed", action="store_true", help="Hide fixed atoms on startup")
    view_arrows = view_cmd.add_mutually_exclusive_group()
    view_arrows.add_argument("--arrows", action="store_true", help="Show displacement arrows on startup")
    view_arrows.add_argument("--no-arrows", action="store_true", help="Hide displacement arrows on startup")
    view_cmd.add_argument("--smoke-test", action="store_true", help="Open window, submit three frames, and exit")
    # Snapshot actual registrations, not a separately maintained command-name list.
    parser.command_names = frozenset(sub.choices)
    return parser


def menu_request(argv, command_names):
    """Return (path_or_none, plain) for menu syntax, otherwise defer to argparse.

    Bare unknown single words remain paths for compatibility. An explicit -- PATH
    allows option-looking paths or paths equal to a registered subcommand name.
    Only --plain may precede that delimiter; batch command arguments stay untouched.
    """
    if '--' in argv:
        index = argv.index('--')
        prefix, paths = argv[:index], argv[index+1:]
        if any(arg != '--plain' for arg in prefix) or len(paths) != 1:
            return None
        return paths[0], '--plain' in prefix
    paths = [arg for arg in argv if arg != '--plain']
    if not paths:
        return None, '--plain' in argv
    if len(paths) == 1 and paths[0] not in command_names and not paths[0].startswith('-'):
        return paths[0], '--plain' in argv
    return None


def emit(data, output):
    if output:
        with new_file(output) as stream:
            stream.write(json_text(data))
    else:
        sys.stdout.write(json_text(data))


def _build_view_args(args):
    if args.color_range is not None and args.color_symmetric:
        raise KitError('--color-range and --color-symmetric are mutually exclusive')
    viewer_args = []
    names = [name for name, _ in (*_VIEW_OPTIONS, *_ISO_OPTIONS, *_COLOR_OPTIONS)]
    names.extend(('cube', 'cube_length_unit', 'color_cube', 'iso', 'bond_scale', 'fixed',
                  'render_png', 'overwrite', 'frame', 'mode_index', 'phase', 'flip_color_sign',
                  'no_iso', 'no_spins', 'hide_fixed', 'light', 'dark', 'arrows', 'no_arrows', 'smoke_test'))
    for name in names:
        value = getattr(args, name)
        flag = _viewer_flag(name)
        if value is True:
            viewer_args.append(flag)
        elif value is not None and value is not False:
            if flag in _NEGATIVE_VIEW_FLAGS:
                viewer_args.append(f'{flag}={value}')
            else:
                viewer_args.extend([flag, str(value)])
    for flag, specs in (('--bond-pair', args.bond_pair), ('--no-bond', args.no_bond)):
        for spec in specs:
            viewer_args.extend([flag, spec])
    return viewer_args


def _analysis_view_options(args, options, enabled, action_flags):
    values = {name: getattr(args, name) for name, _ in (*_VIEW_OPTIONS, *options)}
    values['theme'] = 'light' if args.light else 'dark' if args.dark else None
    values['executable'] = args.viewer
    if not enabled and any(value is not None and value is not False for value in values.values()):
        raise KitError(f'--viewer and viewer options require {action_flags}')
    if values.get('color_range') is not None and values.get('color_symmetric'):
        raise KitError('--color-range and --color-symmetric are mutually exclusive')
    return {name: value for name, value in values.items() if value is not None and value is not False}


def _preflight_cube_outputs(output, artifacts, pngs):
    """Check for PNG collisions and overlaps with analysis outputs before publication."""
    targets = [output, *pngs]
    for path in artifacts:
        if path is not None:
            path = Path(path)
            targets.extend((path, Path(str(path) + '.json')))
    occupied = set()
    for target in targets:
        if target is None:
            continue
        target = Path(target)
        if os.path.lexists(target):
            raise OutputExists(f'Refusing to overwrite: {target}')
        identity = target.resolve()
        if identity in occupied:
            raise OutputExists(f'Refusing to reuse output target: {target}')
        occupied.add(identity)
    for target in sorted(occupied):
        if occupied.intersection(target.parents):
            raise OutputExists(f'Output target overlaps another output path: {target}')


def _cube_mo_command(args):
    single = len(args.paths) == 1
    if not single and (args.write_density_cube is not None or args.planar_csv is not None
                       or args.view or args.render_png is not None):
        raise KitError('--write-density-cube, --planar-csv, --view and --render-png require a single input path')
    if args.render_png is not None and args.render_dir is not None:
        raise KitError('--render-png and --render-dir are mutually exclusive')
    directory = Path(args.render_dir).expanduser() if args.render_dir is not None else None
    pngs = ([directory / (Path(path).stem + '.png') for path in args.paths] if directory is not None
            else [Path(args.render_png).expanduser()] if args.render_png is not None else [])
    viewer = _analysis_view_options(args, _ISO_OPTIONS, args.view or bool(pngs), '--view, --render-png or --render-dir')
    iso_sign = viewer.get('iso_sign') or 'both'
    _preflight_cube_outputs(args.output, (args.write_density_cube, args.planar_csv), pngs)
    if args.view:
        require_x11_display()
    options = CubeOptions(args.dialect, args.length_unit, args.scalar_type, args.scalar_unit)
    analysis = dict(options=options, iso=args.iso, target_enclose_fraction=args.enclose_fraction,
                    norm_atol=args.norm_atol)
    if single:
        report = analyze_mo_cube(args.paths[0], **analysis, planar_axis=args.axis,
                                 write_density_cube=args.write_density_cube, planar_csv=args.planar_csv)
        orbitals = [report]
    else:
        report = analyze_mo_cubes(args.paths, **analysis)
        orbitals = report['orbitals']
    display_isos = []
    for orbital in orbitals:
        if args.view or pngs:
            iso, iso_source, extra_warning = resolve_display_iso(orbital, iso_sign=iso_sign, explicit_iso=args.iso)
            display_isos.append((iso, iso_source))
            if extra_warning is not None and extra_warning not in orbital['warnings']:
                orbital['warnings'].append(extra_warning)
        for warning in orbital['warnings']:
            print(f'WARNING: {warning}', file=sys.stderr)

    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
    for path, orbital, png, (iso, iso_source) in zip(args.paths, orbitals, pngs, display_isos):
        rendered = render_mo_cube_png(path, png, orbital['input']['length_unit'], iso=iso,
                                      expected_sha256=orbital['input']['source']['sha256'], **viewer)
        rendered.update(iso=iso, iso_sign=iso_sign, iso_source=iso_source)
        orbital['rendered_png'] = rendered
    emit(report, args.output)
    if args.view:
        view_mo_cube(args.paths[0], report['input']['length_unit'], iso=display_isos[0][0],
                     expected_sha256=report['input']['source']['sha256'], **viewer)
    return 0


def _cube_esp_command(args):
    density_assertions = (args.density_dialect, args.density_length_unit,
                          args.density_scalar_type, args.density_scalar_unit)
    if args.density_cube is None and any(value is not None for value in density_assertions):
        raise KitError('Density interpretation options require --density-cube')
    density_options = CubeOptions(args.density_dialect or 'auto', args.density_length_unit,
                                  args.density_scalar_type or 'auto', args.density_scalar_unit or 'auto')
    viewer = _analysis_view_options(args, _COLOR_OPTIONS, args.view or args.render_png is not None,
                                    '--view or --render-png')
    pngs = [Path(args.render_png).expanduser()] if args.render_png is not None else []
    _preflight_cube_outputs(args.output, (args.write_esp_cube, args.planar_csv), pngs)
    if args.view:
        require_x11_display()
    report = analyze_esp_cube(
        args.path, options=CubeOptions(args.dialect, args.length_unit, args.scalar_type, args.scalar_unit),
        potential_convention=args.potential_convention, output_convention=args.output_convention,
        esp_unit=args.esp_unit, density_cube=args.density_cube, density_options=density_options,
        density_iso=args.density_iso, grid_atol=args.grid_atol, grid_rtol=args.grid_rtol,
        planar_axis=args.axis, planar_csv=args.planar_csv, write_esp_cube=args.write_esp_cube)
    for warning in report['warnings']:
        print(f'WARNING: {warning}', file=sys.stderr)
    viewer.update(esp_view_options(report))
    if (args.view or pngs) and args.write_esp_cube is None:
        if args.density_cube is None and report['applied_sign_factor'] == -1:
            print('WARNING: The viewer flips mapped colors only. Use --write-esp-cube for converted standalone lobes.',
                  file=sys.stderr)
        if report['unit_conversion_factor'] != 1:
            print('WARNING: The viewer uses native potential units unless --write-esp-cube is supplied.', file=sys.stderr)
    potential_length_unit = report['input']['length_unit']
    if pngs:
        report['rendered_png'] = render_esp_surface_png(args.path, pngs[0], potential_length_unit, **viewer)
    emit(report, args.output)
    if args.view:
        view_esp_surface(args.path, potential_length_unit, **viewer)
    return 0


def _match_trajectory_command(args):
    if args.viewer is not None and not args.view:
        raise KitError('--viewer requires --view')
    if args.export_structure is None and (args.allow_cell_loss or args.structure_format != 'extxyz'):
        raise KitError('--allow-cell-loss and non-default --structure-format require --export-structure')
    if args.output is not None:
        if os.path.lexists(args.output):
            raise OutputExists(f'Refusing to overwrite: {args.output}')
        if args.export_structure is not None and Path(args.output).resolve() in {
            Path(args.export_structure).resolve(), Path(args.export_structure + '.json').resolve(),
        }:
            raise OutputExists(f'Refusing to overwrite overlapping structure export: {args.output}')

    report = match_trajectory(args.output_path, args.trajectory_path, segment=args.segment,
                              energy_tol_hartree=args.energy_tol, requested_step=args.step)
    exported_path = None
    if args.export_structure is not None or args.view:
        frame, matched = select_matched_frame(report, step=args.step)
    with (new_file(args.output) if args.output is not None else nullcontext(sys.stdout)) as stream:
        if args.export_structure is not None:
            exported_path, sidecar_path, export_warnings = export_structure_files(
                frame.structure, args.export_structure, args.structure_format, args.allow_cell_loss)
        stream.write(json_text(report.to_dict()))
    if exported_path is not None:
        for warning in export_warnings:
            print(f'WARNING: {warning}', file=sys.stderr)
        print(f'Wrote {exported_path} and {sidecar_path}', file=sys.stderr)
    for warning in report.warnings:
        print(f'WARNING: {warning}', file=sys.stderr)
    if args.view:
        if exported_path is not None:
            view_structure(exported_path, executable=args.viewer)
        else:
            view_matched_structure(frame.structure, stem=f"step-{matched['step']}", executable=args.viewer)
    return 7 if args.strict and not report.strict_passed else 0


def execute(args):
    if args.command == 'match-trajectory':
        return _match_trajectory_command(args)
    if args.command == 'populations':
        from .population_results import export_population, parse_population, write_population
        report = parse_population(args.path, method=args.method, segment=args.segment, last_only=args.last_only)
        if args.output:
            export_population(args.output, report, args.format)
        else:
            write_population(sys.stdout, report, args.format)
        for warning in report.warnings:
            print(f'WARNING: {warning}', file=sys.stderr)
        for table in report.tables:
            for warning in table.warnings:
                print(f'WARNING: [{table.method} seg {table.segment} #{table.occurrence}] {warning}', file=sys.stderr)
        return 7 if args.strict and not report.all_complete else 0
    if args.command == 'view':
        if args.render_png is not None:
            args.render_png = Path(args.render_png).expanduser()
            if not args.overwrite and os.path.lexists(args.render_png):
                raise OutputExists(f'Refusing to overwrite: {args.render_png}')
        return launch_viewer(args.path, viewer_args=_build_view_args(args), executable=args.viewer)
    if args.command == 'cube-mo':
        return _cube_mo_command(args)
    if args.command == 'cube-esp':
        return _cube_esp_command(args)
    if args.command in {'thermochemistry', 'shermo-read'}:
        from .thermochemistry import parse_element_masses, read_shermo, run_shermo
        from .thermo_builtin import run_builtin_thermochemistry
        if args.output and os.path.lexists(args.output):
            raise OutputExists(f'Refusing to overwrite: {args.output}')
        if args.command == 'shermo-read':
            data = read_shermo(args.path)
        else:
            backend = args.backend or ('shermo' if args.shermo else 'builtin')
            if backend == 'shermo' and not args.shermo:
                raise KitError('--backend shermo requires --shermo PATH')
            if backend == 'builtin' and args.shermo:
                raise KitError('--shermo cannot be combined with --backend builtin; omit --backend or pass --backend shermo')
            element_masses = parse_element_masses(args.element_masses) if args.element_masses else None
            if backend == 'shermo':
                if args.low_frequency == 'truhlar':
                    raise KitError('--low-frequency truhlar is supported by --backend builtin, not external Shermo')
                if (args.symmetry_number is not None
                        or args.low_frequency_cutoff is not None
                        or args.grimme_b_av is not None
                        or any(v is not None for v in (args.scale_zpe, args.scale_heat, args.scale_s, args.scale_cv))):
                    raise KitError(
                        '--symmetry-number, --low-frequency-cutoff, --grimme-b-av, and individual --scale-* '
                        'overrides are for --backend builtin'
                    )
                data = run_shermo(args.path, args.geometry, executable=args.shermo, frame=args.frame,
                                  masses_amu=args.masses_amu, element_masses=element_masses,
                                  multiplicity=args.multiplicity, confirm_reference=args.confirm_reference,
                                  segment=args.segment, block=args.block, temperature=args.temperature_k,
                                  pressure=args.pressure_atm, scale=args.frequency_scale,
                                  low_frequency=args.low_frequency, timeout=args.timeout,
                                  energy_output=args.energy_output, energy_segment=args.energy_segment,
                                  thermo_model=args.thermo_model, active_atoms=args.active_atoms)
            else:
                from .thermo_builtin import DEFAULT_GRIMME_B_AV_KG_M2, DEFAULT_LOW_FREQ_CUTOFF_CM_1
                data = run_builtin_thermochemistry(
                    args.path, args.geometry, frame=args.frame,
                    masses_amu=args.masses_amu, element_masses=element_masses,
                    multiplicity=args.multiplicity, confirm_reference=args.confirm_reference,
                    segment=args.segment, block=args.block, temperature=args.temperature_k,
                    pressure=args.pressure_atm, scale=args.frequency_scale,
                    scale_zpe=args.scale_zpe, scale_heat=args.scale_heat,
                    scale_s=args.scale_s, scale_cv=args.scale_cv,
                    low_frequency=args.low_frequency,
                    low_frequency_cutoff_cm_1=(
                        DEFAULT_LOW_FREQ_CUTOFF_CM_1 if args.low_frequency_cutoff is None else args.low_frequency_cutoff
                    ),
                    grimme_b_av_kg_m2=(
                        DEFAULT_GRIMME_B_AV_KG_M2 if args.grimme_b_av is None else args.grimme_b_av
                    ),
                    symmetry_number=args.symmetry_number,
                    energy_output=args.energy_output, energy_segment=args.energy_segment,
                    thermo_model=args.thermo_model, active_atoms=args.active_atoms,
                )
        emit(data, args.output)
        for warning in data.get('warnings', ()):
            print(f'WARNING: {warning}', file=sys.stderr)
        return 0
    if args.command == 'dos':
        from .dos_results import analyze_dos, export_dos_spectrum
        report = analyze_dos(
            args.paths,
            lineshape=args.lineshape,
            fwhm_ev=args.fwhm_ev,
            voigt_mixing=args.voigt_mixing,
            energy_zero=args.energy_zero,
            e_min_ev=args.e_min,
            e_max_ev=args.e_max,
            points=args.points,
            occ_threshold=args.occ_threshold,
            fermi_energy_ev=args.fermi_energy,
        )
        if args.output:
            written = export_dos_spectrum(args.output, report, plot_png=args.plot_png)
            print('Wrote ' + ', '.join(map(str, written)), file=sys.stderr)
        else:
            if args.plot_png:
                raise KitError('--plot-png requires -o/--output PATH')
            meta = {k: v for k, v in report.items() if k not in {'energy_ev', 'curves'}}
            meta['curve_columns'] = list(report['curves'].keys())
            emit(meta, None)
        for warning in report.get('warnings', ()):
            print(f'WARNING: {warning}', file=sys.stderr)
        return 0
    if args.command == 'band-structure':
        from .band_results import export_band_structure, parse_band_structure
        from .workfunction import extract_fermi
        cell_angstrom = None
        if args.structure:
            st = read_structure(args.structure, args.frame)
            if st.cell is None:
                raise KitError(f'Structure {args.structure} has no cell vectors for reciprocal metric')
            cell_angstrom = st.cell
        if args.fermi_energy is not None and args.output_file is not None:
            raise KitError('Specify either --fermi-energy or --output-file, not both')
        fermi_ev = args.fermi_energy
        fermi_src = None
        if args.output_file is not None:
            finfo = extract_fermi(args.output_file, segment=args.segment)
            fermi_ev = finfo['fermi_ev']
            fermi_src = finfo['source']
        report = parse_band_structure(
            args.path,
            cell_angstrom=cell_angstrom,
            occ_threshold=args.occ_threshold,
            energy_zero=args.energy_zero,
            fermi_energy_ev=fermi_ev,
            fermi_source=fermi_src,
        )
        if args.output:
            written = export_band_structure(
                args.output, report, plot_png=args.plot_png, e_min_ev=args.e_min, e_max_ev=args.e_max
            )
            print('Wrote ' + ', '.join(map(str, written)), file=sys.stderr)
        else:
            if args.plot_png:
                raise KitError('--plot-png requires -o/--output PATH')
            meta = {k: v for k, v in report.items() if k != 'points'}
            emit(meta, None)
        for warning in report.get('warnings', ()):
            print(f'WARNING: {warning}', file=sys.stderr)
        return 0
    if args.command == 'work-function':
        from .workfunction import compute_work_function, export_work_function
        options = CubeOptions(args.dialect, args.length_unit, args.scalar_type, args.scalar_unit)
        report = compute_work_function(
            args.path,
            axis=args.axis,
            cube_options=options,
            potential_convention=args.potential_convention,
            output_file=args.output_file,
            segment=args.segment,
            fermi_energy=args.fermi_energy,
            fermi_unit=args.fermi_unit,
            vacuum_window=tuple(args.vacuum_window) if args.vacuum_window is not None else None,
            dipole_correction=args.dipole_correction,
            slab_margin_angstrom=args.slab_margin,
        )
        if args.output:
            written = export_work_function(args.output, report, plot_png=args.plot_png)
            print('Wrote ' + ', '.join(map(str, written)), file=sys.stderr)
        else:
            if args.plot_png:
                raise KitError('--plot-png requires -o/--output PATH')
            meta = {k: v for k, v in report.items() if k != 'planes'}
            emit(meta, None)
        for warning in report.get('warnings', ()):
            print(f'WARNING: {warning}', file=sys.stderr)
        return 0
    if args.command == 'ir-spectrum':
        from .ir_spectrum import compute_ir_spectrum, export_ir_spectrum
        from .vibration_results import parse_vibration
        report = parse_vibration(args.path, segment=args.segment, block=args.block)
        spectrum = compute_ir_spectrum(
            report,
            lineshape=args.lineshape,
            fwhm_cm_1=args.fwhm,
            scale=args.frequency_scale,
            x_min_cm_1=args.range[0],
            x_max_cm_1=args.range[1],
            points=args.points,
            zero_threshold_cm_1=args.zero_threshold_cm_1,
        )
        if args.output:
            written = export_ir_spectrum(args.output, spectrum, plot_png=args.plot_png)
            print('Wrote ' + ', '.join(map(str, written)), file=sys.stderr)
        else:
            if args.plot_png:
                raise KitError('--plot-png requires -o/--output PATH')
            meta = {k: v for k, v in spectrum.items()
                    if k not in {'grid_cm_1', 'intensity_km_mol_per_cm_1', 'relative_intensity'}}
            emit(meta, None)
        for warning in spectrum.get('warnings', ()):
            print(f'WARNING: {warning}', file=sys.stderr)
        return 0
    if args.command == 'vibration':
        from .vibration_results import (
            build_viewer_scene,
            export_vibration,
            export_viewer_scene,
            parse_threshold,
            parse_vibration,
            write_vibration,
        )
        if args.viewer is not None and not args.view:
            raise KitError('--viewer requires --view')
        needs_geometry = args.format == 'viewer-scene' or args.view
        if needs_geometry:
            if not args.geometry:
                raise KitError('--format viewer-scene and --view require --geometry PATH')
        else:
            if args.geometry is not None or args.fixed_atoms != 'off' or args.frame != -1:
                raise KitError('--geometry, --frame, and --fixed-atoms require --format viewer-scene or --view')
        report = parse_vibration(args.path, segment=args.segment, block=args.block,
                                 zero_threshold_cm_1=parse_threshold(args.zero_threshold_cm_1))
        scene = None
        if args.format == 'viewer-scene':
            if args.output is not None:
                export_viewer_scene(args.output, report, args.geometry, frame=args.frame,
                                    fixed_atoms=args.fixed_atoms)
            else:
                scene = build_viewer_scene(report, args.geometry, frame=args.frame,
                                           fixed_atoms=args.fixed_atoms)
                sys.stdout.write(json_text(scene))
        elif args.output is not None:
            export_vibration(args.output, report, args.format)
        else:
            write_vibration(sys.stdout, report, args.format)
        for warning in report.warnings:
            print(f'WARNING: {warning}', file=sys.stderr)
        if args.view:
            if args.format == 'viewer-scene' and args.output is not None:
                view_structure(args.output, executable=args.viewer)
            else:
                if scene is None:
                    scene = build_viewer_scene(report, args.geometry, frame=args.frame,
                                               fixed_atoms=args.fixed_atoms)
                view_vibration_scene(scene, executable=args.viewer)
        return 7 if args.strict and not report.strict_passed else 0
    if args.command in {"cube-check", "cube-diff", "cube-planar"}:
        if args.command in {"cube-check", "cube-diff"} and args.viewer is not None and not args.view:
            raise KitError('--viewer requires --view')
        if args.command == "cube-check" and not args.view and (
            args.color_cube is not None or args.flip_color_sign or args.colormap is not None
        ):
            raise KitError('--color-cube, --flip-color-sign, and --colormap require --view')
        options = CubeOptions(args.dialect, args.length_unit, args.scalar_type, args.scalar_unit)
        if args.command == "cube-check":
            report = check_cube(args.path, options)
            emit(report, args.output)
        elif args.command == 'cube-planar':
            output = Path(args.output)
            report = write_planar_profile(args.path, output, args.axis, options)
            print(f"Wrote {output} and {Path(str(output) + '.json')}", file=sys.stderr)
        else:
            count = len(args.paths)
            lengths = args.input_length_units or [args.length_unit]*count
            units = args.input_scalar_units or [args.scalar_unit]*count
            if len(lengths) != count or len(units) != count:
                raise KitError("Per-file unit options must match the number of CUBE inputs")
            options = [CubeOptions(args.dialect, length, args.scalar_type, unit) for length, unit in zip(lengths, units)]
            output = Path(args.output)
            report = diff_cubes(args.paths, output, options, args.grid_atol, args.grid_rtol, args.integral_atol)
            print(f"Wrote {output} and {Path(str(output) + '.json')}", file=sys.stderr)
        for warning in report["warnings"]:
            print(f"WARNING: {warning}", file=sys.stderr)
        if args.command == "cube-diff" and args.view:
            view_checked_cube(output, report['output']['length_unit'], iso_sign="both", executable=args.viewer)
        elif args.command == "cube-check" and args.view:
            view_checked_cube(
                args.path,
                report['length_unit'],
                color_cube=args.color_cube,
                flip_color_sign=args.flip_color_sign,
                colormap=args.colormap,
                executable=args.viewer,
            )
        return 0
    if args.command == "generate-input":
        if args.viewer is not None and not args.view:
            raise KitError('--viewer requires --view')
        if args.interactive and args.view:
            raise KitError('--view is for batch generate-input; use v inside the TUI menu')
        values = {name: getattr(args, name) for name in InputSettings.__dataclass_fields__}
        values["cell"] = tuple(args.cell) if args.cell is not None else None
        values["kpoints"] = tuple(args.kpoints)
        values["cube_stride"] = tuple(args.cube_stride) if args.cube_stride is not None else None
        values["center_point"] = tuple(args.center_point) if args.center_point is not None else None
        if args.interactive:
            from .input_tui import run_interactive
            return run_interactive(args.path, args.frame, args.output, InputSettings(**values), plain=args.plain)
        if args.path is None or args.output is None:
            raise KitError("generate-input requires PATH and --output; use --tui for a terminal menu")
        structure = read_structure(args.path, args.frame)
        output, sidecar, warnings = write_input(structure, InputSettings(**values), args.output)
        for warning in warnings:
            print(f"WARNING: {warning}", file=sys.stderr)
        from .density_workflow import bundle_paths
        print("Wrote "+", ".join(map(str, bundle_paths(InputSettings(**values), output))), file=sys.stderr)
        if args.view:
            view_structure(output, executable=args.viewer)
        return 0
    if args.command == "discover":
        emit({"schema_version": SCHEMA_VERSION, "projects": [p.to_dict() for p in discover(args.path)]}, args.output)
        return 0
    if args.command == "export-structure":
        if args.viewer is not None and not args.view:
            raise KitError('--viewer requires --view')
        structure = read_structure(args.path, args.frame)
        output, manifest_path, warnings = export_structure_files(
            structure, args.output, args.format, args.allow_cell_loss)
        for warning in warnings:
            print(f"WARNING: {warning}", file=sys.stderr)
        print(f"Wrote {output} and {manifest_path}", file=sys.stderr)
        if args.view:
            view_structure(output, executable=args.viewer)
        return 0
    run = parse_output(resolve_output(args.path, args.project))
    if args.command == "parse":
        if args.format == "csv":
            if args.output:
                with new_file(args.output) as stream:
                    write_csv(stream, run)
            else:
                write_csv(sys.stdout, run)
        else:
            emit({**run.to_dict(), "quality": quality_report(run)}, args.output)
        return 0
    if args.command == "report":
        report = quality_report(run)
        emit(report, args.output)
        return 7 if args.strict and report["status"] != "passed" else 0
    for path in plot_run(run, args.output, args.kind):
        print(f"Wrote {path}", file=sys.stderr)
    return 0


def _normalize_negative_options(argv):
    command = next((i for i, arg in enumerate(argv) if arg != '--plain'), None)
    if command is None or argv[command] not in {'view', 'cube-mo', 'cube-esp'}:
        return argv
    result = argv[:command + 1]
    tokens = iter(range(command + 1, len(argv)))
    for i in tokens:
        arg = argv[i]
        if arg == '--':
            result.extend(argv[i:])
            break
        if arg in _NEGATIVE_VIEW_FLAGS and i + 1 < len(argv):
            value = argv[i + 1]
            if value.startswith('-') and not value.startswith('--') and (':' in value or ',' in value):
                arg = f'{arg}={value}'  # argparse otherwise treats it as an option.
                next(tokens)
        result.append(arg)
    return result


def main(argv=None):
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    request = menu_request(argv, parser.command_names)
    if request is not None:
        path, plain = request
        try:
            from .main_tui import run_main_menu
            return run_main_menu(path, plain=plain)
        except KitError as exc:
            print(f"cp2kkit: {exc}", file=sys.stderr)
            return exc.code
        except OSError as exc:
            print(f"cp2kkit: filesystem error: {exc}", file=sys.stderr)
            return 2
    args = parser.parse_args(_normalize_negative_options(argv))
    if args.command == "generate-input":
        if args.path is None and args.output is None and sys.stdin.isatty() and sys.stdout.isatty():
            args.interactive = True
        if not args.interactive and (args.path is None or args.output is None):
            parser.error("generate-input requires PATH and --output; use --tui for a terminal menu")
    try:
        return execute(args)
    except KitError as exc:
        print(f"cp2kkit: {exc}", file=sys.stderr)
        return exc.code
    except OSError as exc:
        print(f"cp2kkit: filesystem error: {exc}", file=sys.stderr)
        return 2
