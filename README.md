# ctapipe analysis of Whipple 10m open dataset

The project contains a [pixi](https://pixi.prefix.dev/latest/) env
for the required software and a `Makefile` to run it.

To produce the merged on and off hdf5 files at DL1, run:

```
$ pixi run make download
$ pixi run make
```

To produce only the calibration files, run `pixi run make calibration`.
Pedestal statistics remain in `.ped.mon.h5` files; calibration coefficients are
written to separate `.calibration.h5` files.

Then you can look at the output data using the jupyter notebook:

```
$ pixi run jupyter lab alpha.ipynb
```

## Implemented analysis steps

- Extract pointing from science input files into HDF5 files [./scripts/extract_pointing.py].
- Compute pedestal images and statistics (`build/<kind>/<run>.ped.mon.h5`) with `ctapipe-process` and `ctapipe-calculate-pixel-statistics`.
- Create a pedestal-only `build/flatfield/<run>.calibration.h5`, then use it to process the flatfield (nitrogen LASER) events into DL1 images.
- Compute reusable event-wise flatfield factors in `build/flatfield.factors.h5` with [compute_flatfield_factors.py](scripts/compute_flatfield_factors.py).
- Combine each science run's pedestal statistics with those factors into `build/<kind>/<run>.calibration.h5` using [compute_calibration.py](scripts/compute_calibration.py).
- Apply calibration, cleaning and compute Hillas Parameters using `ctapipe-process`
- Make an alpha plot for detection [./alpha.ipynb]
