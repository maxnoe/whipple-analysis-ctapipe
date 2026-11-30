#!/usr/bin/env python3
"""Create a calibration file from pedestal statistics and optional flatfield factors.

The pedestal images must come from un-subtracted, single-sample Whipple
waveforms with the same ADC-to-photoelectron scaling as the science events.
For these waveforms the integrated image mean is also the per-sample offset.
"""

import argparse
import shutil
from pathlib import Path

import numpy as np
import tables
from astropy.table import Table
from astropy.time import Time
from ctapipe.io.astropy_helpers import read_table, write_table
from ctapipe.io.hdf5dataformat import (
    DL1_CAMERA_COEFFICIENTS_GROUP,
    DL1_PIXEL_STATISTICS_GROUP,
)


def make_coefficients(statistics, flatfield=None):
    """Use each statistics chunk from its start time until the next chunk."""
    statistics = statistics.copy()
    statistics.sort("time_start")
    time = statistics["time_start"]
    if not isinstance(time, Time) or len(time) == 0:
        raise ValueError("Expected non-empty statistics with Time timestamps")
    if not np.all(np.isfinite(time.tai.mjd)) or np.any(np.diff(time.tai.mjd) <= 0):
        raise ValueError("Statistics must have distinct, finite start times")

    mean = np.asarray(statistics["mean"], dtype=np.float64).copy()
    if mean.ndim != 3 or mean.shape[1] != 1:
        raise ValueError("Expected Whipple means with shape (n_chunks, 1, n_pixels)")
    outlier_mask = np.asarray(statistics["outlier_mask"], dtype=bool).copy()
    if outlier_mask.shape != mean.shape:
        raise ValueError("Outlier mask and mean shapes differ")
    is_valid = np.asarray(statistics["is_valid"], dtype=bool)
    is_valid = is_valid.reshape(len(time), -1).all(axis=1)
    outlier_mask |= ~np.isfinite(mean) | ~is_valid[:, None, None]
    # Camera calibration coefficients retain the singleton gain axis.
    factors = np.ones_like(mean)
    if flatfield is not None:
        pixel_factors, invalid = flatfield
        if pixel_factors.shape != mean.shape[2:] or invalid.shape != pixel_factors.shape:
            raise ValueError("Flatfield and pedestal pixel shapes differ")
        factors[:, 0, :] = pixel_factors
        outlier_mask |= invalid[None, None, :]
    # Invalid pixels are handled by CameraCalibrator using outlier_mask.
    mean[outlier_mask] = 0

    return Table({
        "time": time,
        "pedestal_offset": mean,
        "factor": factors,
        "time_shift": np.zeros_like(mean),
        "outlier_mask": outlier_mask,
        "is_valid": is_valid,
    })


def compute_calibration(input_path, output_path, flatfield_path=None, overwrite=False):
    """Create a separate calibration file, preserving the pedestal statistics input."""
    if input_path.resolve() == output_path.resolve():
        raise ValueError("Calibration output must differ from pedestal statistics input")
    if flatfield_path is not None and flatfield_path.resolve() == output_path.resolve():
        raise ValueError("Calibration output must differ from flatfield factors input")
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"{output_path} exists; use --overwrite")
    statistics_group = f"{DL1_PIXEL_STATISTICS_GROUP}/sky_pedestal_image"
    coefficients = {}
    with tables.open_file(input_path) as h5file:
        for node in h5file.iter_nodes(statistics_group, classname="Table"):
            if not node.name.startswith("tel_"):
                continue
            flatfield = None
            if flatfield_path is not None:
                factors = read_table(flatfield_path, f"/flatfield_factors/{node.name}")
                if len(factors) != 1:
                    raise ValueError("Expected one flatfield factor vector per telescope")
                flatfield = (
                    np.asarray(factors["factor"][0]),
                    np.asarray(factors["outlier_mask"][0], dtype=bool),
                )
            coefficients[node.name] = make_coefficients(
                read_table(h5file, node._v_pathname), flatfield
            )
    if not coefficients:
        raise ValueError(f"No sky pedestal statistics in {input_path}")

    shutil.copyfile(input_path, output_path)
    for name, table in coefficients.items():
        write_table(
            table, output_path, f"{DL1_CAMERA_COEFFICIENTS_GROUP}/{name}",
            overwrite=True,
        )
    return sum(len(table) for table in coefficients.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Whipple pedestal statistics HDF5 file")
    parser.add_argument("output", type=Path, help="Output .calibration.h5 file")
    parser.add_argument(
        "--flatfield-factors", type=Path,
        help="Precomputed flatfield factors; omit for pedestal-only calibration",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace output file")
    args = parser.parse_args()
    count = compute_calibration(
        args.input, args.output, flatfield_path=args.flatfield_factors,
        overwrite=args.overwrite,
    )
    print(f"Wrote {count} calibration coefficient rows to {args.output}")


if __name__ == "__main__":
    main()
