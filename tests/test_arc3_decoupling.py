"""ARC-3 tests: decoupled validation/resolution plans, rendering, manifests, and output planning."""

from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from unittest.mock import patch

from cp2kkit.density_workflow import DensityDifferencePlan, render_atom_map_csv
from cp2kkit.errors import KitError
from cp2kkit.input_editor import compatibility
from cp2kkit.input_tui import Menu
from cp2kkit.inputgen import (
    DFTInputPlan,
    InputSettings,
    PlannedOutputFile,
    build_manifest,
    generate_input,
    plan_output_files,
    prepare_input,
    protected_source_paths,
    publish_input,
    render_input,
    write_input,
)
from cp2kkit.structure import Structure
from cp2kkit.xtb import XTBInputPlan
from tests.synthetic_cp2k_data import basis_entry, potential_entry


def _make_data_dir(root: Path) -> Path:
    data = root / "cp2k_data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "BASIS_MOLOPT").write_text(
        basis_entry("O", "DZVP-MOLOPT-SR-GTH-q6", "TZVP-MOLOPT-GTH-q6")
        + basis_entry("H", "DZVP-MOLOPT-SR-GTH-q1", "TZVP-MOLOPT-GTH-q1")
        + basis_entry("Fe", "DZVP-MOLOPT-SR-GTH-q16"),
        encoding="utf-8",
    )
    (data / "GTH_POTENTIALS").write_text(
        potential_entry("O", 6, "GTH-PBE-q6", "GTH-BLYP-q6")
        + potential_entry("H", 1, "GTH-PBE-q1", "GTH-BLYP-q1")
        + potential_entry("Fe", 16, "GTH-PBE-q16"),
        encoding="utf-8",
    )
    (data / "BASIS_ADMM_UZH").write_text(
        basis_entry("O", "admm-dzp-q6") + basis_entry("H", "admm-dzp-q1"),
        encoding="utf-8",
    )
    (data / "t_c_g.dat").write_text("synthetic t_c_g\n", encoding="utf-8")
    (data / "dftd3.dat").write_text("synthetic dftd3\n", encoding="utf-8")
    (data / "rVV10_kernel_table.dat").write_text("synthetic rvv10\n", encoding="utf-8")
    return data


class Arc3DecouplingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data_dir = _make_data_dir(self.root)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CP2K_DATA_DIR", None)

        self.water = Structure(
            ["O", "H", "H"],
            [[0.0, 0.0, 0.0], [0.757, 0.586, 0.0], [-0.757, 0.586, 0.0]],
            None,
            None,
            {"path": str(self.root / "water.xyz")},
        )
        self.water_periodic = Structure(
            ["O", "H", "H"],
            [[5.0, 5.0, 5.0], [5.757, 5.586, 5.0], [4.243, 5.586, 5.0]],
            [[15.0, 0.0, 0.0], [0.0, 15.0, 0.0], [0.0, 0.0, 15.0]],
            [True, True, True],
            {"path": str(self.root / "water_pbc.extxyz")},
        )
        self.dimer = Structure(
            ["O", "H", "H", "O", "H", "H"],
            [
                [0.0, 0.0, 0.0],
                [0.757, 0.586, 0.0],
                [-0.757, 0.586, 0.0],
                [3.0, 0.0, 0.0],
                [3.757, 0.586, 0.0],
                [2.243, 0.586, 0.0],
            ],
            None,
            None,
            {"path": str(self.root / "dimer.xyz")},
        )

    def test_prepare_input_does_not_render_build_manifest_or_write_files(self):
        before = set(self.root.iterdir())
        cases = [
            ("dft", self.water, InputSettings(periodic="NONE"), DFTInputPlan),
            ("xtb", self.water, InputSettings(periodic="NONE", method="GFN1-xTB"), XTBInputPlan),
            (
                "cdd",
                self.dimer,
                InputSettings(
                    periodic="NONE",
                    density_difference=True,
                    fragment_a_indices="1-3",
                    fragment_a_charge=0,
                    fragment_a_multiplicity=1,
                    fragment_b_charge=0,
                    fragment_b_multiplicity=1,
                ),
                DensityDifferencePlan,
            ),
        ]
        with (
            patch("cp2kkit.inputgen.render_input", side_effect=AssertionError("must not render")),
            patch("cp2kkit.inputgen.render_dft_input", side_effect=AssertionError("must not render DFT")),
            patch("cp2kkit.inputgen.build_manifest", side_effect=AssertionError("must not build manifest")),
            patch("cp2kkit.inputgen.build_dft_manifest", side_effect=AssertionError("must not build DFT manifest")),
            patch("cp2kkit.xtb.render_xtb", side_effect=AssertionError("must not render xTB")),
            patch("cp2kkit.xtb.build_xtb_manifest", side_effect=AssertionError("must not build xTB manifest")),
            patch("cp2kkit.density_workflow.render_difference", side_effect=AssertionError("must not render CDD")),
            patch("cp2kkit.density_workflow.build_difference_manifest", side_effect=AssertionError("must not build CDD manifest")),
        ):
            for name, structure, settings, expected_type in cases:
                with self.subTest(case=name):
                    plan = prepare_input(structure, settings)
                    self.assertIsInstance(plan, expected_type)
                    with self.assertRaises(FrozenInstanceError):
                        plan.warnings = ()  # type: ignore[misc]
        self.assertEqual(set(self.root.iterdir()), before)

    def test_stage_composition_matches_generate_input_across_representative_matrix(self):
        dd = str(self.data_dir)
        cases = [
            ("gpw_energy", self.water, InputSettings(periodic="NONE")),
            ("gpw_geo_opt", self.water, InputSettings(periodic="NONE", run_type="GEO_OPT", fixed_atoms="1")),
            (
                "cell_opt_kpoints",
                self.water_periodic,
                InputSettings(run_type="CELL_OPT", scf="diag", smearing=300.0, kpoints=(2, 2, 2), dispersion="d3bj"),
            ),
            ("gapw_ae", self.water, InputSettings(periodic="NONE", basis="ae-pob-tzvp")),
            ("uzh_pbe", self.water, InputSettings(periodic="NONE", basis="uzh-pbe-dzvp")),
            (
                "meta_gga_nonlocal",
                self.water,
                InputSettings(
                    periodic="NONE",
                    functional="B97M-rV",
                    libxc_available=True,
                    allow_pbe_potential=True,
                    data_dir=dd,
                ),
            ),
            (
                "extra_cubes",
                self.water,
                InputSettings(
                    periodic="NONE",
                    electron_density=True,
                    hartree_potential=True,
                    mo_cubes=True,
                    mo_nhomo=2,
                    mo_nlumo=1,
                ),
            ),
            ("hybrid_pbe0_periodic", self.water_periodic, InputSettings(functional="PBE0", run_type="ENERGY_FORCE", data_dir=dd)),
            ("hybrid_hse06", self.water_periodic, InputSettings(functional="HSE06", data_dir=dd)),
            ("hybrid_admm", self.water, InputSettings(periodic="NONE", functional="PBE0", admm=True, data_dir=dd)),
            ("hybrid_ri_hfx", self.water, InputSettings(periodic="NONE", functional="PBE0", ri_hfx=True, data_dir=dd)),
            (
                "hybrid_ri_admms",
                self.water,
                InputSettings(periodic="NONE", functional="PBE0", admm=True, ri_hfx=True, admm_variant="ADMMS", data_dir=dd),
            ),
            ("vib_mol", self.water, InputSettings(periodic="NONE", run_type="VIBRATIONAL_ANALYSIS")),
            ("vib_periodic", self.water_periodic, InputSettings(run_type="VIBRATIONAL_ANALYSIS", fixed_atoms="1")),
            ("xtb_gfn1", self.water, InputSettings(periodic="NONE", method="GFN1-xTB")),
            ("xtb_gfn0", self.water, InputSettings(periodic="NONE", method="GFN0-xTB")),
            ("xtb_gfn2_diag", self.water, InputSettings(periodic="NONE", method="GFN2-xTB", tblite_available=True, scf="diag", xtb_accuracy=0.5)),
            (
                "cdd_bundle",
                self.dimer,
                InputSettings(
                    periodic="NONE",
                    density_difference=True,
                    fragment_a_indices="1-3",
                    fragment_a_charge=0,
                    fragment_a_multiplicity=1,
                    fragment_b_charge=0,
                    fragment_b_multiplicity=1,
                    write_json=True,
                ),
            ),
        ]
        for name, structure, settings in cases:
            with self.subTest(case=name):
                plan = prepare_input(structure, settings)
                text = render_input(plan)
                manifest = build_manifest(plan, text)
                direct_text, direct_manifest = generate_input(structure, settings)
                self.assertEqual(text, direct_text)
                self.assertEqual(manifest, direct_manifest)
                self.assertEqual(build_manifest(plan), direct_manifest)

    def test_mutating_built_manifest_does_not_mutate_plan(self):
        plan = prepare_input(
            self.water,
            InputSettings(periodic="NONE", functional="PBE0", admm=True, data_dir=str(self.data_dir)),
        )
        m1 = build_manifest(plan)
        m1["warnings"].append("mutated")
        m1["method_profile"]["hfx"]["fraction"] = 0.99
        m1["kinds"]["O"]["basis"] = "TAMPERED"
        m2 = build_manifest(plan)
        self.assertNotIn("mutated", m2["warnings"])
        self.assertEqual(m2["method_profile"]["hfx"]["fraction"], 0.25)
        self.assertNotEqual(m2["kinds"]["O"]["basis"], "TAMPERED")

    def test_plan_output_files_and_protected_sources_for_single_and_cdd(self):
        out_single = self.root / "single.inp"
        single_settings = InputSettings(
            periodic="NONE",
            functional="PBE0",
            admm=True,
            data_dir=str(self.data_dir),
            write_json=True,
        )
        single_plan = prepare_input(self.water, single_settings)
        planned, manifest = plan_output_files(single_plan, out_single)
        self.assertFalse(out_single.exists())
        self.assertEqual([item.kind for item in planned], ["cp2k_input", "manifest_json"])
        for item in planned:
            self.assertIsInstance(item, PlannedOutputFile)
            self.assertEqual(item.sha256, hashlib.sha256(item.content.encode("utf-8")).hexdigest())
            self.assertEqual(item.size_bytes, len(item.content.encode("utf-8")))
        self.assertEqual(planned[0].content, manifest["input_text"])
        protected = protected_source_paths(single_plan)
        self.assertIn(str(self.root / "water.xyz"), protected)
        self.assertTrue(any(p.endswith("BASIS_MOLOPT") for p in protected))
        self.assertTrue(any(p.endswith("BASIS_ADMM_UZH") for p in protected))
        self.assertTrue(any(p.endswith("GTH_POTENTIALS") for p in protected))

        out_cdd = self.root / "cdd.inp"
        cdd_settings = InputSettings(
            periodic="NONE",
            density_difference=True,
            fragment_a_indices="1-3",
            fragment_a_charge=0,
            fragment_a_multiplicity=1,
            fragment_b_charge=0,
            fragment_b_multiplicity=1,
            write_json=True,
        )
        cdd_plan = prepare_input(self.dimer, cdd_settings)
        cdd_planned, cdd_manifest = plan_output_files(
            cdd_plan,
            out_cdd,
            recorded_output_paths=["cdd.inp", "cdd-fragment-A.inp", "cdd-fragment-B.inp", "cdd-atom-map.csv", "cdd.inp.json"],
        )
        self.assertEqual(
            [item.kind for item in cdd_planned],
            ["cp2k_input", "fragment_a_input", "fragment_b_input", "atom_map_csv", "manifest_json"],
        )
        self.assertEqual(cdd_planned[3].content, render_atom_map_csv(cdd_plan.atom_mapping))
        self.assertEqual(cdd_manifest["density_difference"]["output_paths"][0], "cdd.inp")
        self.assertFalse(out_cdd.exists())

    def test_publish_input_matches_write_input_bytes(self):
        plan = prepare_input(self.water, InputSettings(periodic="NONE", write_json=True))
        out1 = self.root / "via_publish.inp"
        out2 = self.root / "via_write.inp"
        publish_input(plan, out1)
        write_input(self.water, InputSettings(periodic="NONE", write_json=True), out2)
        self.assertEqual(out1.read_bytes(), out2.read_bytes())
        self.assertEqual(json.loads(Path(f"{out1}.json").read_text()), json.loads(Path(f"{out2}.json").read_text()))

    def test_input_editor_compatibility_validates_without_rendering(self):
        xyz = self.root / "water.xyz"
        xyz.write_text("3\nsynthetic\nO 0 0 0\nH 0.757 0.586 0\nH -0.757 0.586 0\n", encoding="utf-8")
        values = {name: getattr(InputSettings(periodic="NONE"), name) for name in InputSettings.__dataclass_fields__}
        values.update({"path": str(xyz), "frame": -1, "output": str(self.root / "out.inp")})
        stdout = io.StringIO()
        menu = Menu(stdin=io.StringIO(), stdout=stdout, plain=True)
        with patch("cp2kkit.inputgen.render_input", side_effect=AssertionError("validation must not render")):
            compatibility(menu, values)
        self.assertEqual(stdout.getvalue(), "")
        values["multiplicity"] = 2
        with patch("cp2kkit.inputgen.render_input", side_effect=AssertionError("validation must not render")):
            compatibility(menu, values)
        self.assertIn("Warning: draft needs attention:", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
