ON_INPUTS := $(wildcard data/on/*.fz.xz)
OFF_INPUTS := $(wildcard data/off/*.fz.xz)
FF_INPUTS := $(wildcard data/flatfield/*.fz.xz)

INPUTS := $(ON_INPUTS) $(OFF_INPUTS)
ALL_INPUTS := $(INPUTS) $(FF_INPUTS)

PEDESTAL_IMAGES := $(patsubst data/%.fz.xz,build/%.ped.dl1.h5,$(ALL_INPUTS))
PEDESTAL_STATS := $(patsubst data/%.fz.xz,build/%.ped.mon.h5,$(ALL_INPUTS))
CALIBRATION := $(patsubst data/%.fz.xz,build/%.calibration.h5,$(ALL_INPUTS))

POINTING := $(patsubst data/%.fz.xz,build/%.pointing.mon.h5,$(INPUTS))

DL1_ON := $(patsubst data/%.fz.xz,build/%.dl1.h5,$(ON_INPUTS))
DL1_OFF := $(patsubst data/%.fz.xz,build/%.dl1.h5,$(OFF_INPUTS))
DL1_FF := $(patsubst data/%.fz.xz,build/%.dl1.h5,$(FF_INPUTS))
FF_STATS := $(patsubst data/%.fz.xz,build/%.ff.mon.h5,$(FF_INPUTS))

PYTHON ?= python

.PHONY: all
all: calibration build/on.dl1.h5 build/off.dl1.h5 $(DL1_FF) $(FF_STATS)

.PHONY: calibration
calibration: $(CALIBRATION)

.PHONY: dl1
dl1: $(DL1_ON) $(DL1_OFF) $(DL1_FF)

.PHONY: pointing
pointing: $(POINTING)

.DELETE_ON_ERROR:
.SECONDARY: $(PEDESTAL_IMAGES) $(PEDESTAL_STATS) $(CALIBRATION) $(POINTING) $(DL1_FF)

build:
	mkdir -p $@ $@/on $@/off $@/flatfield

clean:
	rm -rf build

build/%.pointing.mon.h5: data/%.fz.xz scripts/extract_pointing.py | build
	$(PYTHON) scripts/extract_pointing.py "$<" "$@" --overwrite

build/flatfield/%.dl1.h5: data/flatfield/%.fz.xz build/flatfield/%.calibration.h5 configs/process_flatfield.yaml | build
	ctapipe-process \
		--config configs/process_flatfield.yaml \
		--input "$<" \
		--output "$@" \
		--HDF5MonitoringSource.input_files "$(word 2,$^)" \
		--provenance-log="$@.provlog" \
		--log-file="$@.log" \
		--overwrite \
		--log-level=INFO \
		--progress

build/%.dl1.h5: data/%.fz.xz build/%.pointing.mon.h5 build/%.calibration.h5 configs/process_dl0_to_dl1.yaml | build
	ctapipe-process \
		--config configs/process_dl0_to_dl1.yaml \
		--input "$<" \
		--output "$@" \
		--HDF5MonitoringSource.input_files "$(word 2,$^)" \
		--HDF5MonitoringSource.input_files "$(word 3,$^)" \
		--provenance-log="$@.provlog" \
		--log-file="$@.log" \
		--overwrite \
		--log-level=INFO \
		--progress

build/%.ped.dl1.h5: data/%.fz.xz configs/process_pedestal.yaml | build
	ctapipe-process \
		--config configs/process_pedestal.yaml \
		--input "$<" \
		--output "$@" \
		--provenance-log="$@.provlog" \
		--log-file="$@.log" \
		--overwrite \
		--log-level=INFO \
		--progress

build/%.ped.mon.h5: build/%.ped.dl1.h5 configs/calculate_pixel_stats.yaml | build
	ctapipe-calculate-pixel-statistics \
		--config configs/calculate_pixel_stats.yaml \
		--input_url "$<" \
		--output_path "$@" \
		--provenance-log="$@.provlog" \
		--log-file="$@.log" \
		--overwrite  \
		--log-level=INFO

# Calibrate the flatfield events using only their own pedestal statistics.
build/flatfield/%.calibration.h5: build/flatfield/%.ped.mon.h5 scripts/compute_calibration.py | build
	$(PYTHON) scripts/compute_calibration.py "$<" "$@" --overwrite

# Compute the event-wise flatfield factors once for all science runs.
build/flatfield.factors.h5: $(DL1_FF) scripts/compute_flatfield_factors.py | build
	$(PYTHON) scripts/compute_flatfield_factors.py $(DL1_FF) --output "$@" --overwrite

build/%.calibration.h5: build/%.ped.mon.h5 build/flatfield.factors.h5 scripts/compute_calibration.py | build
	$(PYTHON) scripts/compute_calibration.py "$<" "$@" \
		--flatfield-factors build/flatfield.factors.h5 --overwrite


build/flatfield/%.ff.mon.h5: build/flatfield/%.dl1.h5 configs/calculate_flatfield_pixel_stats.yaml | build
	ctapipe-calculate-pixel-statistics \
		--config configs/calculate_flatfield_pixel_stats.yaml \
		--input_url "$<" \
		--output_path "$@" \
		--provenance-log="$@.provlog" \
		--log-file="$@.log" \
		--overwrite \
		--log-level=INFO


build/on.dl1.h5: $(DL1_ON)
	ctapipe-merge -o $@ $(DL1_ON)


build/off.dl1.h5: $(DL1_OFF)
	ctapipe-merge -o $@ $(DL1_OFF)


build/raw10_run_summary.csv:
	curl -sSfL https://zenodo.org/records/16890876/files/raw10_run_summary.csv.xz?download=1 | xz -d -c > $@


download: scripts/download.py | data
	python $<

data:
	mkdir -p data


.PHONY: clean download

# keep intermediate files
.PRECIOUS: build/%.ped.mon.h5 build/%.calibration.h5
