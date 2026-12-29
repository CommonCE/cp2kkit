"""Pure-stdlib IR spectrum broadening (Lorentzian / Gaussian) and optional PNG plotting.

Requires observed CP2K VIB|IR int (KM/Mole) values; never fabricates intensities
when missing. Core CSV + schema 0.1.0 JSON generation uses standard library only;
PNG plotting uses optional Matplotlib (exit code 6 when absent).
"""
import csv
import math
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .errors import KitError, MissingDependency
from .io import json_text, new_file
from .models import SCHEMA_VERSION
from .vibration_results import VibrationReport

IR_LINESHAPES = ('lorentzian', 'gaussian')
LN2_2 = 2.0 * math.sqrt(2.0 * math.log(2.0))  # FWHM / sigma for Gaussian


def compute_ir_spectrum(
    report: VibrationReport,
    *,
    lineshape: str = 'lorentzian',
    fwhm_cm_1: float = 20.0,
    scale: float = 1.0,
    x_min_cm_1: float = 400.0,
    x_max_cm_1: float = 4000.0,
    points: int = 1801,
    zero_threshold_cm_1: float = 0.0,
) -> dict:
    """Compute a broadened IR spectrum from a VibrationReport with observed IR intensities."""
    lineshape = lineshape.strip().lower()
    if lineshape not in IR_LINESHAPES:
        raise KitError(f'IR lineshape must be one of {", ".join(IR_LINESHAPES)}')
    for value, name in ((fwhm_cm_1, 'fwhm_cm_1'), (scale, 'scale')):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0.0:
            raise KitError(f'{name} must be finite and positive')
    for value, name in ((x_min_cm_1, 'x_min_cm_1'), (x_max_cm_1, 'x_max_cm_1'),
                        (zero_threshold_cm_1, 'zero_threshold_cm_1')):
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0.0:
            raise KitError(f'{name} must be finite and nonnegative')
    if x_max_cm_1 <= x_min_cm_1:
        raise KitError('x_max_cm_1 must be greater than x_min_cm_1')
    if type(points) is not int or not 2 <= points <= 50001:
        raise KitError('points must be an integer in [2, 50001]')

    if not report.modes:
        raise KitError('Vibration report contains no modes to broaden')
    intensities = report.ir_intensities
    if len(intensities) != len(report.modes) or not report.has_ir_intensities:
        raise KitError(
            'No CP2K IR intensities (VIB|IR int (KM/Mole)) found in this vibration block; '
            'enable INTENSITIES T and dipole MOMENTS in CP2K (cp2kkit never fabricates intensities)'
        )
    if any(q is None for q in intensities):
        raise KitError('Incomplete IR intensity rows across mode groups; refusing partial broadening')

    peaks: list[dict] = []
    excluded_nonpositive = 0
    for mode, ir_q in zip(report.modes, intensities):
        if ir_q.value < 0.0:
            raise KitError(f'Negative IR intensity ({ir_q.value:g} km/mol at line {ir_q.source.line}) is unphysical')
        raw_freq = mode.frequency.value
        if raw_freq <= zero_threshold_cm_1:
            excluded_nonpositive += 1
            continue
        peaks.append({
            'ordinal': mode.ordinal,
            'mode_id': mode.mode_id,
            'raw_frequency_cm_1': raw_freq,
            'scaled_frequency_cm_1': raw_freq * scale,
            'ir_intensity_km_mol': ir_q.value,
            'frequency_line': mode.frequency.source.line,
            'intensity_line': ir_q.source.line,
        })
    if not peaks:
        raise KitError('No positive vibrational modes remain above zero_threshold_cm_1 for IR broadening')

    warnings: list[str] = []
    if not report.strict_passed:
        warnings.append('Vibration report did not pass strict completeness checks; inspect warnings before trusting IR peaks.')
    if excluded_nonpositive:
        warnings.append(
            f'Excluded {excluded_nonpositive} nonpositive/near-zero mode(s) (<= {zero_threshold_cm_1:g} cm^-1) '
            'from the broadened IR spectrum.'
        )

    step = (x_max_cm_1 - x_min_cm_1) / (points - 1)
    grid = [x_min_cm_1 + i * step for i in range(points)]
    y_vals = [0.0] * points

    if lineshape == 'lorentzian':
        gamma = 0.5 * fwhm_cm_1
        gamma2 = gamma * gamma
        prefactor = gamma / math.pi
        for peak in peaks:
            nu0 = peak['scaled_frequency_cm_1']
            amp = peak['ir_intensity_km_mol']
            if amp == 0.0:
                continue
            for idx, x in enumerate(grid):
                dx = x - nu0
                y_vals[idx] += amp * prefactor / (dx * dx + gamma2)
    else:
        sigma = fwhm_cm_1 / LN2_2
        inv_2s2 = 0.5 / (sigma * sigma)
        prefactor = 1.0 / (sigma * math.sqrt(2.0 * math.pi))
        for peak in peaks:
            nu0 = peak['scaled_frequency_cm_1']
            amp = peak['ir_intensity_km_mol']
            if amp == 0.0:
                continue
            for idx, x in enumerate(grid):
                dx = x - nu0
                arg = dx * dx * inv_2s2
                if arg < 700.0:
                    y_vals[idx] += amp * prefactor * math.exp(-arg)

    max_y = max(y_vals) if y_vals else 0.0
    rel_vals = [y / max_y if max_y > 0.0 else 0.0 for y in y_vals]
    in_window = sum(1 for p in peaks if x_min_cm_1 <= p['scaled_frequency_cm_1'] <= x_max_cm_1)
    if in_window < len(peaks):
        warnings.append(
            f'{len(peaks) - in_window} peak(s) fall outside the [{x_min_cm_1:g}, {x_max_cm_1:g}] cm^-1 grid window.'
        )

    return {
        'schema_version': SCHEMA_VERSION,
        'operation': 'ir_spectrum',
        'parser': {'name': 'cp2kkit', 'version': __version__},
        'software': 'CP2K',
        'source': dict(report.source),
        'segment': report.segment,
        'block': report.block,
        'strict_vibration_passed': report.strict_passed,
        'lineshape': lineshape,
        'normalization': 'area_normalized_kernel_per_cm_1',
        'fwhm_cm_1': float(fwhm_cm_1),
        'frequency_scale': float(scale),
        'range_cm_1': [float(x_min_cm_1), float(x_max_cm_1)],
        'points': points,
        'wavenumber_unit': 'cm^-1',
        'peak_intensity_unit': 'km/mol',
        'broadened_intensity_unit': 'km/(mol*cm^-1)',
        'peak_count': len(peaks),
        'excluded_nonpositive_count': excluded_nonpositive,
        'max_broadened_intensity': max_y,
        'peaks': peaks,
        'grid_cm_1': grid,
        'intensity_km_mol_per_cm_1': y_vals,
        'relative_intensity': rel_vals,
        'warnings': warnings,
    }


def export_ir_spectrum(
    output_path: str | Path,
    spectrum: dict,
    *,
    plot_png: bool = False,
) -> list[Path]:
    """Write IR spectrum exclusively: CSV + JSON sidecar, plus optional Matplotlib PNG."""
    target = Path(output_path)
    if plot_png or target.suffix.lower() == '.png':
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
        except ImportError as exc:
            raise MissingDependency(
                'Matplotlib is required for IR spectrum PNG plotting; install cp2kkit[plot] or export CSV/JSON instead'
            ) from exc
        png_path = target if target.suffix.lower() == '.png' else target.with_suffix('.png')
        csv_path = png_path.with_suffix('.csv')
        json_path = png_path.with_suffix('.json')
    elif target.suffix.lower() == '.json':
        png_path = None
        json_path = target
        csv_path = target.with_suffix('.csv')
    else:
        png_path = None
        csv_path = target
        json_path = Path(str(target) + '.json')

    # Pre-check exclusive targets so we never leave partial sibling files on collision.
    from .errors import OutputExists
    import os
    targets = [p for p in (png_path, csv_path, json_path) if p is not None]
    for path in targets:
        if os.path.lexists(path):
            raise OutputExists(f'Refusing to overwrite: {path}')

    written: list[Path] = []
    with new_file(csv_path) as handle:
        writer = csv.writer(handle, lineterminator='\n')
        writer.writerow(['wavenumber_cm_1', 'intensity_km_mol_per_cm_1', 'relative_intensity'])
        for x, y, r in zip(spectrum['grid_cm_1'], spectrum['intensity_km_mol_per_cm_1'], spectrum['relative_intensity']):
            writer.writerow([f'{x:.4f}', f'{y:.10g}', f'{r:.10g}'])
    written.append(csv_path.resolve())

    meta = {k: v for k, v in spectrum.items()
            if k not in {'grid_cm_1', 'intensity_km_mol_per_cm_1', 'relative_intensity'}}
    meta['csv_path'] = str(csv_path.resolve())
    if png_path is not None:
        meta['png_path'] = str(png_path.resolve())
    with new_file(json_path) as handle:
        handle.write(json_text(meta))
    written.append(json_path.resolve())

    if png_path is not None:
        fig, ax = plt.subplots(figsize=(8.0, 4.5), dpi=150)
        ax.plot(spectrum['grid_cm_1'], spectrum['intensity_km_mol_per_cm_1'], color='#1f4e79', linewidth=1.4,
                label=f"{spectrum['lineshape'].capitalize()} (FWHM={spectrum['fwhm_cm_1']:g} cm$^{{-1}}$)")
        max_y = spectrum['max_broadened_intensity'] or 1.0
        max_peak = max((p['ir_intensity_km_mol'] for p in spectrum['peaks']), default=1.0) or 1.0
        scale_stick = 0.85 * max_y / max_peak
        for peak in spectrum['peaks']:
            x0 = peak['scaled_frequency_cm_1']
            if spectrum['range_cm_1'][0] <= x0 <= spectrum['range_cm_1'][1]:
                ax.vlines(x0, 0.0, peak['ir_intensity_km_mol'] * scale_stick, color='#999999', linewidth=0.9, alpha=0.8)
        ax.set_xlim(spectrum['range_cm_1'][1], spectrum['range_cm_1'][0])  # Standard spectroscopic IR axis
        ax.set_ylim(bottom=0.0)
        ax.set_xlabel('Wavenumber (cm$^{-1}$)')
        ax.set_ylabel('Broadened IR intensity (km mol$^{-1}$ / cm$^{-1}$)')
        ax.set_title(f"Simulated IR Spectrum ({Path(spectrum['source']['path']).name})")
        ax.legend(frameon=False)
        ax.grid(True, linestyle=':', alpha=0.35)
        fig.tight_layout()
        with new_file(png_path, binary=True) as handle:
            fig.savefig(handle, format='png')
        plt.close(fig)
        written.insert(0, png_path.resolve())

    return written
