#!/usr/bin/env python3
"""Compute reusable event-averaged flatfield factors from calibrated DL1 images."""

import argparse
from pathlib import Path

import numpy as np
from astropy.table import Table
from ctapipe.containers import PixelStatus
from ctapipe.instrument import SubarrayDescription
from ctapipe.io import TableLoader, write_table


def flatfield_factors(images, valid_pixels=None):
    """Return inverse event-averaged relative responses and invalid-pixel mask.

    Use a fixed set of finite, valid pixels for every event's camera mean.
    Ignore events with a non-positive camera mean.
    """
    images = np.asarray(images, dtype=np.float64)
    if images.ndim != 2 or images.shape[0] == 0:
        raise ValueError("Expected non-empty flatfield images (n_events, n_pixels)")
    valid = np.isfinite(images).all(axis=0)
    if valid_pixels is not None:
        valid &= valid_pixels
    if not valid.any():
        raise ValueError("No valid flatfield pixels")

    charges = images[:, valid]
    event_mean = charges.mean(axis=1)
    good_events = np.isfinite(event_mean) & (event_mean > 0)
    if not good_events.any():
        raise ValueError("No flatfield events with a positive, finite camera mean")
    relative_response = np.full(images.shape[1], np.nan)
    relative_response[valid] = (
        charges[good_events] / event_mean[good_events, None]
    ).mean(axis=0)
    invalid = ~np.isfinite(relative_response) | (relative_response <= 0)
    factors = np.ones(images.shape[1])
    np.divide(1, relative_response, out=factors, where=~invalid)
    return factors, invalid


def read_flatfield_factors(paths, tel_id):
    """Read pedestal-subtracted, un-flatfielded Whipple DL1 charges."""
    images = []
    valid_pixels = []
    for path in paths:
        with TableLoader(path, dl1_images=True, dl1_parameters=False) as loader:
            events = loader.read_telescope_events(telescopes=[tel_id])
            image = np.asarray(events["image"], dtype=np.float64)
            images.append(image)
            valid = np.isfinite(image).all(axis=0)
            if "pixel_status" in events.colnames:
                valid &= ~PixelStatus.is_invalid(events["pixel_status"]).any(axis=0)
            valid_pixels.append(valid)
    return flatfield_factors(
        np.concatenate(images), np.logical_and.reduce(valid_pixels)
    )


def compute_flatfield_factors(paths, output, overwrite=False):
    """Store one constant factor vector per telescope, pooling input events."""
    if output.exists() and not overwrite:
        raise FileExistsError(f"{output} exists; use --overwrite")
    if any(output.resolve() == path.resolve() for path in paths):
        raise ValueError("Output must differ from the input DL1 files")
    subarray = SubarrayDescription.from_hdf(paths[0])
    factors = {}
    for tel_id in subarray.tel_ids:
        factor, invalid = read_flatfield_factors(paths, tel_id)
        factors[tel_id] = Table({"factor": [factor], "outlier_mask": [invalid]})
    subarray.to_hdf(output, mode="w")
    for tel_id, table in factors.items():
        write_table(table, output, f"/flatfield_factors/tel_{tel_id:03d}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="+", help="Pedestal-subtracted DL1 files with unity gain factors")
    parser.add_argument("--output", type=Path, required=True, help="Output flatfield factor HDF5 file")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    compute_flatfield_factors(args.input, args.output, overwrite=args.overwrite)
    print(f"Wrote flatfield factors to {args.output}")


if __name__ == "__main__":
    main()
