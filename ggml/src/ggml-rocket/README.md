# ggml-rocket

Optional Rockchip RK3588(S) NPU backend for the mainline `rocket` DRM-accel driver. It is built when
the top-level option `LLAMA_ROCKET=ON` (or ggml option `GGML_ROCKET=ON`) is enabled and registers a
`ROCKET` accel device automatically; no `GGML_BACKEND_PATH` is needed for an in-tree build.

The vendor `rknpu` / `librknnrt` backend (`LLAMA_RKNPU2`) was removed; `LLAMA_ROCKET` is the only
Rockchip NPU backend in this repository.

Vendored from these MIT-licensed upstream projects:

- `ggml-rocket` <https://github.com/gregordinary/ggml-rocket> at commit
  `320772147108a50630d6cbcb6cbf6e2d48cf68b2`
- `rocket-userspace` <https://github.com/gregordinary/rocket-userspace> at commit
  `12254e48d965abe50b643109f14f9e0f318eeac6`

The backend offloads prefill `MUL_MAT`, `MUL_MAT_ID` and `FLASH_ATTN_EXT` to the NPU via
`/dev/accel/accel0`; decode and all other ops stay on the CPU backend. Quantized GGUFs must disable
llama.cpp's CPU weight repacking (`--repack 0` / `--no-repack`, or `no-repack = true` under `[*]`
in server presets) so weights are not kept in a CPU-only `CPU_REPACK` buffer; with repacking enabled
the scheduler never sends those ops to Rocket. Build prerequisites are the
mainline `drm/rocket_accel.h` uAPI header, `libdrm` pkg-config metadata, and a C++20 compiler.

Usage, environment variables, and benchmark notes: [docs/rocket.md](../../../docs/rocket.md).

The upstream license files are kept alongside the sources:

- [LICENSE](LICENSE) (ggml-rocket)
- [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES) (ggml boilerplate notice)
- [rocket-userspace/LICENSE](rocket-userspace/LICENSE) (rocket-userspace)
