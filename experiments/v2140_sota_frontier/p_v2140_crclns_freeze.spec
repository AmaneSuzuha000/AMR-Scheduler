{
  "arms": [
    "CRC_LNS_v4",
    "CRC_LNS_v3",
    "TS_BDY23",
    "HGTS_XLG23",
    "SPGA_JL26",
    "CPSAT_Warm"
  ],
  "budget_scope": "Instance/Shop setup, common certified bounds, verified FIFO incumbent, and arm search",
  "cp_sat_workers": 1,
  "files": {
    "amr_sched/baselines/spga_cor2026.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "39c17f0eded70017af6592d82ae602cbaaf9883dd5c5a7d54461666b231822e8"
    },
    "amr_sched/unified_runtime/integrated_model.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "1e4f522937e5e74f53998b3894a377170bab314a5b3f932b9e02c44473d6cdf8"
    },
    "experiments/v2100_codesign_sota/crc_lns_v3.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "4d5ec4a47c4d91036cc4aaf3ea00bf7baca2ce179638ef62e22e029bb12675fb"
    },
    "experiments/v2120_scientific_breakthroughs/wp4_statistics.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "ef52a85ba23b4fac69babf3655febbc50ce1054d769a17fabd33c8c4889de773"
    },
    "experiments/v2140_sota_frontier/crc_lns_v4.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "3262c5d8ace46e1f934ebd6ba978c1c161d170f406537aef2cdcfe35a59d842a"
    },
    "experiments/v2140_sota_frontier/run_wp3_crclns_v4.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "6b0e40c519d8f52312f4bff469996b7e8ca80f7701580a80cf73d6fe9deac421"
    },
    "experiments/v260_integrated_prod_logistics/exact_joint_cpsat.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "d669a49287e9e3cb2ac9f180f57a10b805e435deb84ac238f467d90ad992f3b2"
    },
    "experiments/v260_integrated_prod_logistics/joint_schedulers.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "874ba87f6ca09f55ddbba4bf149d0982b61eb2b0f08284f0d14d3d492163fa26"
    },
    "experiments/v270_commitment_dynamic_opt/crc_lns_solver.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "bfbf0fb6ad626c2cc20aa2fa2f13dae518eb471975f89749918a51a325f826cb"
    },
    "experiments/v280_high_concurrency_traffic/crc_lns_v280.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "fcad8f4e46b84cb56e4bfb2f8dd89c631b154d4d7d10c3c02c5796a6672d6659"
    },
    "experiments/v290_world_sota/crc_lns_v290.py": {
      "encoding": "lf_canonical_utf8",
      "sha256": "983e11f3365bb235a4d06f6058c69a751e9bbe46c26fb51f54b6b7479b0a714a"
    },
    "pyproject.toml": {
      "encoding": "lf_canonical_utf8",
      "sha256": "1b0aee800c1532227e914c38fa5b9d2ee1eb26e87097070c72a1a0c49fc9329a"
    }
  },
  "freeze_sha256": "02e14cf3342c1229fd7ec12ffc7389644db12ce67333d9e1543cf881aba8187e",
  "inference": "Exact two-sided paired Wilcoxon with midranks and Holm within each width and overall",
  "instances": [
    {
      "W": 15,
      "budget_s": 10.0,
      "seed": 14301
    },
    {
      "W": 15,
      "budget_s": 10.0,
      "seed": 14302
    },
    {
      "W": 15,
      "budget_s": 10.0,
      "seed": 14303
    },
    {
      "W": 15,
      "budget_s": 10.0,
      "seed": 14304
    },
    {
      "W": 25,
      "budget_s": 15.0,
      "seed": 14301
    },
    {
      "W": 25,
      "budget_s": 15.0,
      "seed": 14302
    },
    {
      "W": 25,
      "budget_s": 15.0,
      "seed": 14303
    },
    {
      "W": 25,
      "budget_s": 15.0,
      "seed": 14304
    },
    {
      "W": 35,
      "budget_s": 25.0,
      "seed": 14301
    },
    {
      "W": 35,
      "budget_s": 25.0,
      "seed": 14302
    },
    {
      "W": 35,
      "budget_s": 25.0,
      "seed": 14303
    },
    {
      "W": 35,
      "budget_s": 25.0,
      "seed": 14304
    },
    {
      "W": 50,
      "budget_s": 40.0,
      "seed": 14301
    },
    {
      "W": 50,
      "budget_s": 40.0,
      "seed": 14302
    },
    {
      "W": 50,
      "budget_s": 40.0,
      "seed": 14303
    },
    {
      "W": 50,
      "budget_s": 40.0,
      "seed": 14304
    }
  ],
  "mode": "HOLDOUT",
  "run_count": 96,
  "schema": "amr.v2140.wp3.freeze.v2",
  "threads": {
    "MKL_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1"
  },
  "versions": {
    "numpy": "2.4.5",
    "ortools": "9.15.6755",
    "python": "3.14.2",
    "scipy": "1.17.1"
  }
}
