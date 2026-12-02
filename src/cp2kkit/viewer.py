"""Optional GUI and headless bridge to the standalone cp2kkit-viewer binary."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path

from .errors import KitError, MissingDependency, OutputExists, ParseError
from .io import json_text
from .structure import BOHR_TO_ANGSTROM, Structure, xyz_text

VIEWER_ENV_VAR = 'CP2KKIT_VIEWER'
VIEWER_BINARY_NAMES = ('cp2kkit-viewer', 'cp2kkit-viewer-prototype')
CUBE_LENGTH_UNITS = ('bohr', 'angstrom')
COLORMAPS = ('rainbow', 'rwb', 'coolwarm', 'viridis', 'plasma', 'inferno')
ISO_SIGNS = ('pos', 'both', 'neg')
ISO_STYLES = ('smooth', 'solid', 'wireframe')
ISO_PALETTES = ('vesta', 'mo-rb', 'mo-gp')
VIEW_AXES = ('x', 'y', 'z')
DISPLAY_MODES = ('ball', 'space', 'atoms')
_NO_DISPLAY_FLAGS = frozenset({'-h', '--help', '-V', '--version'})


def _env_viewer_candidates():
    """Candidate viewer binaries installed in the active Python environment."""
    dirs = []
    for directory in (Path(sys.executable).parent, Path(sys.prefix) / 'bin'):
        if directory not in dirs:
            dirs.append(directory)
    return tuple(directory / name for directory in dirs for name in VIEWER_BINARY_NAMES)


def _is_executable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def find_viewer_executable(explicit=None) -> Path:
    """Locate the cp2kkit-viewer executable without building or modifying files."""
    if explicit is not None:
        candidate = Path(explicit).expanduser()
        if not _is_executable_file(candidate):
            raise KitError(f'Viewer executable not found or not executable: {candidate}')
        return candidate.resolve()

    env_value = os.environ.get(VIEWER_ENV_VAR, '').strip()
    if env_value:
        candidate = Path(env_value).expanduser()
        if not _is_executable_file(candidate):
            raise KitError(
                f'{VIEWER_ENV_VAR} does not point to an executable file: {candidate}'
            )
        return candidate.resolve()

    for candidate in _env_viewer_candidates():
        if _is_executable_file(candidate):
            return candidate.resolve()

    for name in VIEWER_BINARY_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()

    raise MissingDependency(
        'cp2kkit-viewer executable not found. Install the companion `cp2kkit-viewer` '
        f'package/binary into this Python environment or PATH, or set {VIEWER_ENV_VAR} / --viewer.'
    )


def require_x11_display() -> None:
    """Verify an X11 display is configured before starting the GUI binary."""
    if not os.environ.get('DISPLAY', '').strip():
        raise KitError(
            'Viewer requires an X11 display (DISPLAY is not set). '
            'Enable X11 forwarding or WSLg before opening the viewer.'
        )


def viewer_version(executable=None) -> str | None:
    """Query the companion binary without opening a window."""
    exe = find_viewer_executable(executable)
    try:
        completed = subprocess.run([str(exe), '--version'], check=False, capture_output=True, text=True)
    except OSError as exc:
        raise KitError(f'Failed to query viewer version ({exe}): {exc}') from exc
    return completed.stdout.strip() or None


def _is_render_flag(arg):
    return arg == '--render-png' or arg.startswith('--render-png=')


def launch_viewer(path=None, *, viewer_args=(), executable=None, on_launch=None) -> int:
    """Run cp2kkit-viewer in the foreground and return its exit status (0 on success)."""
    extra = []
    for arg in map(str, viewer_args):
        if arg.startswith('--render-png='):
            target = arg.split('=', 1)[1]
            if not target:
                raise KitError('Missing path for --render-png')
            extra.extend(('--render-png', target))
        else:
            extra.append(arg)
    rendering = any(_is_render_flag(arg) for arg in extra)
    exe = find_viewer_executable(executable)
    needs_display = not rendering and not any(arg in _NO_DISPLAY_FLAGS for arg in extra)
    if needs_display:
        require_x11_display()

    cmd = [str(exe)]
    if path is not None:
        cmd.append(str(Path(path).expanduser()))
    cmd.extend(extra)

    if on_launch is not None:
        on_launch(cmd)

    try:
        if rendering:
            completed = subprocess.run(cmd, check=False, capture_output=True, text=True)
        elif needs_display:
            completed = subprocess.run(cmd, check=False, stderr=subprocess.PIPE, text=True)
        else:
            completed = subprocess.run(cmd, check=False)
    except OSError as exc:
        raise KitError(f'Failed to launch viewer ({exe}): {exc}') from exc

    if completed.returncode != 0:
        detail = (completed.stderr or '').strip()
        suffix = f': {detail}' if detail else ''
        raise KitError(f'Viewer exited with status {completed.returncode}{suffix}')
    if rendering:
        # Keep the CLI's stdout available for the analysis JSON.
        sys.stderr.write(completed.stdout)
        sys.stderr.write(completed.stderr)
    return 0


def view_structure(path, *, executable=None, viewer_args=(), on_launch=None) -> int:
    """Open an existing structure, CP2K input/restart, Molden, or scene file in the viewer."""
    return launch_viewer(path, viewer_args=viewer_args, executable=executable, on_launch=on_launch)


def view_matched_structure(structure: Structure, *, stem='matched-step', executable=None,
                           viewer_args=(), on_launch=None) -> int:
    """Stage just the selected frame for the lifetime of the foreground viewer."""
    safe_stem = ''.join(ch if ch.isalnum() or ch in '._-' else '_'
                        for ch in Path(stem).stem).strip('._') or 'matched-step'
    extended = structure.cell is not None
    suffix = '.extxyz' if extended else '.xyz'
    frame_text = xyz_text(structure, extended=extended)
    with tempfile.TemporaryDirectory(prefix='cp2kkit-viewer-') as tmpdir:
        frame_path = Path(tmpdir) / (safe_stem + suffix)
        frame_path.write_text(frame_text, encoding='utf-8')
        return launch_viewer(frame_path, viewer_args=viewer_args, executable=executable, on_launch=on_launch)


def _file_sha256(path):
    digest = hashlib.sha256()
    try:
        with Path(path).expanduser().open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
    except OSError as exc:
        raise ParseError(f'Failed to read CUBE file: {path}: {exc}') from exc
    return digest.hexdigest()


def _verify_file_sha256(path, expected_sha256, label):
    if expected_sha256 is not None and _file_sha256(path) != expected_sha256:
        raise ParseError(f'{label} SHA-256 mismatch: {path}')


@contextmanager
def _stage_color_cube_if_needed(color_path, expected_length_unit, expected_sha256=None):
    """Resolve overlay unit syntax and verify the very stream used for staging."""
    if expected_length_unit not in CUBE_LENGTH_UNITS:
        raise KitError(f'Unsupported viewer color CUBE length unit: {expected_length_unit}')
    color_path = Path(color_path).expanduser()
    error = ParseError if expected_sha256 is not None else KitError
    digest = hashlib.sha256() if expected_sha256 is not None else None
    try:
        source = color_path.open('rb')
    except OSError as exc:
        raise error(f'Failed to read CUBE file: {color_path}: {exc}') from exc

    def read(method, *args):
        try:
            data = method(*args)
        except OSError as exc:
            raise error(f'Failed to read CUBE file: {color_path}: {exc}') from exc
        if digest is not None:
            digest.update(data)
        return data

    with ExitStack() as stack:
        with source:
            header = [read(source.readline) for _ in range(6)]
            rewritten = _color_cube_header(color_path, expected_length_unit, header, error)
            if rewritten is not None:
                tmpdir = stack.enter_context(tempfile.TemporaryDirectory(prefix='cp2kkit-viewer-'))
                path = Path(tmpdir) / 'color.cube'
                with path.open('wb') as stream:
                    stream.writelines(rewritten)
                    for chunk in iter(lambda: read(source.read, 1024 * 1024), b''):
                        stream.write(chunk)
                path.chmod(0o400)
            else:
                path = color_path
                if digest is not None:
                    while read(source.read, 1024 * 1024):
                        pass
            if digest is not None and digest.hexdigest() != expected_sha256:
                raise ParseError(f'Color CUBE SHA-256 mismatch: {color_path}')
        yield path


def _color_cube_header(color_path, expected_length_unit, header, error):
    marker, metadata, origin, *axes = header
    if not origin:
        raise error(f'Invalid viewer color CUBE header: {color_path}')
    fields = []
    for axis in axes:
        field = re.match(rb'[ \t]*([+-]?[0-9]+)(?=[ \t])', axis)
        if not field:
            raise error(f'Invalid viewer color CUBE header: {color_path}')
        fields.append(field)
    try:
        counts = [int(field[1]) for field in fields]
    except ValueError as exc:
        raise error(f'Invalid viewer color CUBE grid counts: {color_path}') from exc
    if not all(counts):
        raise error(f'Invalid viewer color CUBE grid counts: {color_path}')
    declared = (re.search(rb'(?:^|\s)length_unit=(bohr|angstrom)(?=[;\s]|$)', metadata)
                if marker.startswith(b'cp2kkit ') else None)
    unit = declared[1] if declared else None
    bohr = expected_length_unit == 'bohr'
    if bohr:
        direct = all(n > 0 for n in counts) and unit != b'angstrom'
    else:
        direct = all(n < 0 for n in counts) and marker.strip() != b'-Quickstep-' and unit != b'bohr'
    if direct:
        return None
    # Both viewer versions honor count signs for an unrecognized producer.
    rewritten = [b'cp2kkit viewer-color-cube\n',
                 f'length_unit={expected_length_unit}; OUTER LOOP: X, MIDDLE LOOP: Y, INNER LOOP: Z\n'.encode('ascii'),
                 origin]
    for axis, field, n in zip(axes, fields, counts):
        count = abs(n) if bohr else -abs(n)
        rewritten.append(axis[:field.start(1)] + str(count).encode('ascii') + axis[field.end(1):])
    return rewritten


def view_cube(
    path,
    *,
    length_unit=None,
    color_cube=None,
    color_cube_length_unit=None,
    expected_sha256=None,
    color_cube_expected_sha256=None,
    flip_color_sign=False,
    colormap=None,
    iso=None,
    iso_sign=None,
    cell=None,
    iso_style=None,
    iso_opacity=None,
    iso_palette=None,
    color_range=None,
    color_symmetric=False,
    colorbar_label=None,
    no_colorbar=False,
    boundary=None,
    no_cell=False,
    no_axes=False,
    view_axis=None,
    rot=None,
    zoom=None,
    mode=None,
    theme=None,
    render_png=None,
    width=None,
    height=None,
    supersample=None,
    transparent=False,
    executable=None,
    viewer_args=(),
    on_launch=None,
) -> int:
    """Open a CUBE volumetric field in the viewer with optional color-cube mapping."""
    args = []
    if length_unit is not None:
        if length_unit not in CUBE_LENGTH_UNITS:
            raise KitError(f'Unsupported viewer CUBE length unit: {length_unit}')
        args.extend(['--cube-length-unit', length_unit])
    if cell is not None:
        args.extend(['--cell', str(Path(cell).expanduser())])
    if color_cube is not None:
        color_index = len(args) + 1
        args.extend(['--color-cube', str(Path(color_cube).expanduser())])
    if flip_color_sign:
        args.append('--flip-color-sign')
    if colormap is not None:
        if colormap not in COLORMAPS:
            raise KitError(f'Unsupported viewer colormap: {colormap}')
        args.extend(['--colormap', colormap])
    if iso is not None:
        args.extend(['--iso', str(iso)])
    if iso_sign is not None:
        if iso_sign not in ISO_SIGNS:
            raise KitError(f'Unsupported viewer iso sign: {iso_sign}')
        args.extend(['--iso-sign', iso_sign])
    if color_range is not None and color_symmetric:
        raise KitError('--color-range and --color-symmetric are mutually exclusive')
    for flag, value, choices in (
        ('--iso-style', iso_style, ISO_STYLES),
        ('--iso-palette', iso_palette, ISO_PALETTES),
        ('--view-axis', view_axis, VIEW_AXES),
        ('--mode', mode, DISPLAY_MODES),
        ('theme', theme, ('light', 'dark')),
    ):
        if value is not None and value not in choices:
            raise KitError(f'Unsupported viewer {flag}: {value}')
    for flag, value in (
        ('--iso-style', iso_style), ('--iso-opacity', iso_opacity), ('--iso-palette', iso_palette),
        ('--colorbar-label', colorbar_label), ('--view-axis', view_axis), ('--zoom', zoom),
        ('--mode', mode), ('--width', width), ('--height', height), ('--supersample', supersample),
        ('--render-png', Path(render_png).expanduser() if render_png is not None else None),
    ):
        if value is not None:
            args.extend([flag, str(value)])
    for flag, value in (('--boundary', boundary), ('--rot', rot), ('--color-range', color_range)):
        if value is not None:
            args.append(f'{flag}={value}')
    for flag, enabled in (
        ('--color-symmetric', color_symmetric), ('--no-colorbar', no_colorbar),
        ('--no-cell', no_cell), ('--no-axes', no_axes), ('--transparent', transparent),
    ):
        if enabled:
            args.append(flag)
    if theme is not None:
        args.append(f'--{theme}')
    args.extend(str(arg) for arg in viewer_args)
    with ExitStack() as stack:
        if color_cube is not None:
            if color_cube_length_unit is not None:
                staged = stack.enter_context(_stage_color_cube_if_needed(
                    color_cube, color_cube_length_unit, color_cube_expected_sha256))
                args[color_index] = str(staged)
            else:
                _verify_file_sha256(color_cube, color_cube_expected_sha256, 'Color CUBE')
        _verify_file_sha256(path, expected_sha256, 'Primary CUBE')
        return launch_viewer(path, viewer_args=args, executable=executable, on_launch=on_launch)


def view_checked_cube(path, length_unit, *, expected_sha256=None, color_cube_expected_sha256=None, **kwargs) -> int:
    """Open an analyzed CUBE using its resolved unit, without guessing unknown units."""
    if length_unit is None:
        raise KitError('Cannot view CUBE with unknown spatial unit; select an explicit length unit or dialect')
    return view_cube(path, length_unit=length_unit, expected_sha256=expected_sha256,
                     color_cube_expected_sha256=color_cube_expected_sha256, **kwargs)


def render_cube_png(path, output_png, length_unit, *, color_cube_length_unit=None,
                    expected_sha256=None, color_cube_expected_sha256=None, **kwargs) -> dict:
    """Render to a new file and record the exact invocation and output bytes."""
    output = Path(output_png).expanduser()
    if os.path.lexists(output):
        raise OutputExists(f'Refusing to overwrite: {output}')
    extra = tuple(str(arg) for arg in kwargs.pop('viewer_args', ()))
    if any(_is_render_flag(arg) or arg == '--overwrite' for arg in extra):
        raise KitError('The PNG export target cannot be overridden or overwritten')
    on_launch = kwargs.pop('on_launch', None)
    command = []

    def record(cmd):
        command.extend(cmd)
        if on_launch is not None:
            on_launch(list(cmd))

    view_checked_cube(path, length_unit, color_cube_length_unit=color_cube_length_unit,
                      expected_sha256=expected_sha256, color_cube_expected_sha256=color_cube_expected_sha256,
                      render_png=output, viewer_args=extra, on_launch=record, **kwargs)
    if output.is_symlink() or not output.is_file():
        raise KitError(f'Viewer did not create a regular PNG file: {output}')
    try:
        _verify_file_sha256(path, expected_sha256, 'Primary CUBE')
        color_cube = kwargs.get('color_cube')
        if color_cube is not None:
            _verify_file_sha256(color_cube, color_cube_expected_sha256, 'Color CUBE')
    except ParseError:
        output.unlink(missing_ok=True)
        raise
    digest = hashlib.sha256()
    size = 0
    with output.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
            size += len(chunk)
    return {'path': str(output.resolve()), 'sha256': digest.hexdigest(), 'size_bytes': size,
            'viewer_version': viewer_version(command[0]), 'command': command}


def view_mo_cube(path, length_unit, *, iso=None, iso_sign='both', expected_sha256=None,
                 color_cube_expected_sha256=None, **kwargs) -> int:
    """Open a signed molecular orbital; show both lobes by default."""
    return view_checked_cube(path, length_unit, iso=iso, iso_sign=iso_sign, expected_sha256=expected_sha256,
                             color_cube_expected_sha256=color_cube_expected_sha256, **kwargs)


def render_mo_cube_png(path, output_png, length_unit, *, iso=None, iso_sign='both', expected_sha256=None,
                       color_cube_expected_sha256=None, **kwargs) -> dict:
    """Render a signed molecular orbital PNG; show both lobes by default."""
    return render_cube_png(path, output_png, length_unit, iso=iso, iso_sign=iso_sign,
                           expected_sha256=expected_sha256, color_cube_expected_sha256=color_cube_expected_sha256,
                           **kwargs)


def esp_view_options(report):
    """Select viewer options; pass the potential's resolved length unit separately."""
    potential = report['esp_cube'] if 'esp_cube' in report else report['input']['source']
    options = dict(applied_sign_factor=report['applied_sign_factor'],
                   esp_cube_path=report.get('esp_cube', {}).get('path'), expected_sha256=potential['sha256'])
    if 'density_input' in report:
        density = report['density_input']
        iso = report['surface_analysis']['density_iso_e_per_bohr3']
        if density['scalar_unit'] == 'e/angstrom^3':
            iso /= BOHR_TO_ANGSTROM**3
        options.update(density_cube=density['source']['path'], density_length_unit=density['length_unit'],
                       density_iso=iso, expected_sha256=density['source']['sha256'],
                       color_cube_expected_sha256=potential['sha256'])
    return options


def _esp_surface_args(potential_path, length_unit, *, density_cube=None, density_length_unit=None,
                      density_iso=0.001, applied_sign_factor=1, esp_cube_path=None, colormap=None,
                      expected_sha256=None, color_cube_expected_sha256=None):
    potential = esp_cube_path if esp_cube_path is not None else potential_path
    flip = esp_cube_path is None and applied_sign_factor == -1
    hashes = dict(expected_sha256=expected_sha256, color_cube_expected_sha256=color_cube_expected_sha256)
    if density_cube is None:
        return potential, length_unit, dict(iso_sign='both', flip_color_sign=flip, colormap=colormap, **hashes)
    return density_cube, density_length_unit, dict(
        iso=density_iso, iso_sign='pos', color_cube=potential, color_cube_length_unit=length_unit,
        flip_color_sign=flip, colormap='rwb' if colormap is None else colormap, **hashes)


def view_esp_surface(potential_path, length_unit, *, density_cube=None, density_length_unit=None,
                     density_iso=0.001, applied_sign_factor=1, esp_cube_path=None, colormap=None,
                     expected_sha256=None, color_cube_expected_sha256=None, **kwargs) -> int:
    """Open the ESP field, optionally mapped onto a positive density isosurface."""
    path, unit, options = _esp_surface_args(
        potential_path, length_unit, density_cube=density_cube, density_length_unit=density_length_unit,
        density_iso=density_iso, applied_sign_factor=applied_sign_factor, esp_cube_path=esp_cube_path,
        colormap=colormap, expected_sha256=expected_sha256, color_cube_expected_sha256=color_cube_expected_sha256)
    return view_checked_cube(path, unit, **options, **kwargs)


def render_esp_surface_png(potential_path, output_png, length_unit, *, density_cube=None, density_length_unit=None,
                           density_iso=0.001, applied_sign_factor=1, esp_cube_path=None, colormap=None,
                           expected_sha256=None, color_cube_expected_sha256=None, **kwargs) -> dict:
    """Render an ESP PNG without applying the sign conversion twice."""
    path, unit, options = _esp_surface_args(
        potential_path, length_unit, density_cube=density_cube, density_length_unit=density_length_unit,
        density_iso=density_iso, applied_sign_factor=applied_sign_factor, esp_cube_path=esp_cube_path,
        colormap=colormap, expected_sha256=expected_sha256, color_cube_expected_sha256=color_cube_expected_sha256)
    return render_cube_png(path, output_png, unit, **options, **kwargs)


def view_vibration_scene(
    scene,
    *,
    cell=None,
    executable=None,
    viewer_args=(),
    on_launch=None,
) -> int:
    """Stage a cp2kkit-viewer-scene-v1 dict to a temporary file, view it, and clean up."""
    args = []
    if cell is not None:
        args.extend(['--cell', str(Path(cell).expanduser())])
    args.extend(str(arg) for arg in viewer_args)
    with tempfile.TemporaryDirectory(prefix='cp2kkit-viewer-') as tmpdir:
        scene_path = Path(tmpdir) / 'vibration-scene.json'
        scene_path.write_text(json_text(scene), encoding='utf-8')
        return launch_viewer(
            scene_path,
            viewer_args=args,
            executable=executable,
            on_launch=on_launch,
        )


def view_input_draft(
    input_text: str,
    *,
    stem: str = 'draft',
    executable=None,
    viewer_args=(),
    on_launch=None,
) -> int:
    """Stage a rendered CP2K input draft to a temporary .inp file, view it, and clean up."""
    safe_stem = ''.join(ch if (ch.isalnum() or ch in '._-') else '_' for ch in Path(stem).stem).strip('._')
    if not safe_stem:
        safe_stem = 'draft'
    with tempfile.TemporaryDirectory(prefix='cp2kkit-viewer-') as tmpdir:
        draft_path = Path(tmpdir) / f'{safe_stem}.inp'
        draft_path.write_text(input_text, encoding='utf-8')
        return launch_viewer(
            draft_path,
            viewer_args=viewer_args,
            executable=executable,
            on_launch=on_launch,
        )
