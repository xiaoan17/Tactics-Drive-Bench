# Data License and Attribution

## 1. Source dataset

The Hurong-19 driving missions in this repository are derived from the **SWIFTraj** Hurong Intersection dataset:

- Zenodo dataset: **SWIFTraj-Hurong-Intersections**, DOI [`10.5281/zenodo.18616239`](https://doi.org/10.5281/zenodo.18616239)
- Upstream code and digital twin project: [`XinkaiJi/SWIFTraj-Digital-Twin`](https://github.com/XinkaiJi/SWIFTraj-Digital-Twin)
- License declared in the SWIFTraj Zenodo record metadata: **Creative Commons Attribution 4.0 International (CC BY 4.0)**
  - License URL: <https://creativecommons.org/licenses/by/4.0/>
- Note on upstream access: downloads from Zenodo are marked `restricted` (access request on Zenodo). Please respect the upstream project and dataset authors' access procedures when downloading original recordings or full-resolution imagery.

## 2. What is redistributed here under CC BY 4.0

Under the CC BY 4.0 license metadata declared on the source Zenodo record, we redistribute only **derived, local-coordinate 20 s task slices** under `benchmarks/hurong-19/`:

- Vector road regions / topology and the assigned guide reference polyline;
- Initial 10-frame ego history and initial mission definitions;
- The local referee replay states for the 20-second non-reactive evaluation window and the reference logged ego progress used as the CLS* denominator;
- Derived per-scenario metric values in `results/` and `docs/data/`.

We do **not** redistribute UAV aerial photographs, video frames, raster basemap images, or personal identifiers. Local coordinate frames of different scenes are not a global georeferenced map.

## 3. How to attribute

When using the data or derived benchmark results, please cite both:

1. This benchmark repository (`Tactics-Drive-Bench`, see `CITATION.cff`); and
2. The upstream SWIFTraj dataset (Zenodo DOI `10.5281/zenodo.18616239`) and SWIFTraj Digital Twin repository.

If you modify the scenarios or prompts, please indicate your modifications.

## 4. Code license

All source code (`tactics_bench/`, `tools/`, `tests/`, `docs/*.js`, `docs/*.css`) is released under the **MIT License** (see `LICENSE`). Code and dataset licenses apply independently.
