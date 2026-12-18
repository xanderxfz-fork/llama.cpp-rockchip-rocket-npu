# Mainline Rocket NPU backend

`LLAMA_ROCKET` adds an optional Rockchip NPU backend for the mainline kernel's in-tree `rocket`
DRM-accel driver. It uses the MIT-licensed
[ggml-rocket](https://github.com/gregordinary/ggml-rocket) and
[rocket-userspace](https://github.com/gregordinary/rocket-userspace) projects, vendored under
`ggml/src/ggml-rocket/`.

This path talks to the mainline `rocket` driver through `/dev/accel/accel0`. It emits NPU
register programs in userspace and offloads prefill `MUL_MAT`, `MUL_MAT_ID` (MoE experts) and
`FLASH_ATTN_EXT` to the NPU. Decode (`M = 1`) and all other operations stay on the CPU backend.

The vendor `rknpu` driver backend (`LLAMA_RKNPU2` / `ggml-rknpu2`) was removed; this is the only
Rockchip NPU backend in this repository. See [Migration from RKNPU2](#migration-from-rknpu2).

## Backend

| CMake option | Driver | Device node | Backend |
| --- | --- | --- | --- |
| `-DLLAMA_ROCKET=ON` | in-tree `rocket` | `/dev/accel/accel0` | `ggml-rocket` |

## Migration from RKNPU2

The vendor `rknpu` driver stack (`-DLLAMA_RKNPU2=ON`, `GGML_RKNPU2`, `ggml-rknpu2`, and
`librknnrt`) was removed. Only the mainline `rocket` stack is supported now.

- `-DLLAMA_RKNPU2=ON` and `-DGGML_RKNPU2=ON` fail at configure time with an explicit error. Use
  `-DLLAMA_ROCKET=ON` instead, or omit both options to build CPU-only.
- The out-of-tree `rknpu` kernel module and vendor BSP kernels are no longer supported. Rocket
  requires a mainline kernel with the in-tree `rocket` driver and `/dev/accel/accel0`.
- Use a fresh build directory when switching an existing checkout; old build directories can keep
  stale `libggml-rknpu2.so` files and cached `LLAMA_RKNPU2` / `GGML_RKNPU2` values.
- The old backend's settings (`RKNPU_HYBRID`, `RKNPU_DEVICE`, `RKNPU_CORES`, `RKNPU_DOMAINS`) have
  no Rocket equivalents. Rocket uses the `ROCKET_*` variables below. Hybrid quantization and NPU
  decode are not part of this backend: prefill runs on the NPU and decode stays on the CPU.
- The old implementation remains available in git history if you need to compare behavior or
  recover the vendor stack.

## Requirements

- An RK3588 or RK3588S board. The vendored library also carries RK3576 code paths, but this guide
  is validated on a FriendlyElec NanoPi R6S (RK3588S) with kernel `7.3.8-edge-rockchip64`
  (DietPi / Debian 13, 7.9 GiB RAM).
- A mainline kernel with the `rocket` driver bound to the NPU and `/dev/accel/accel0` present:

  ```sh
  lsmod | grep rocket
  ls -l /dev/accel/accel0
  cat /sys/class/devfreq/*npu*/cur_freq
  ```

- A checkout of this repository that contains the Rocket backend:

  ```sh
  git clone https://github.com/xanderxfz-fork/llama.cpp-rockchip-rocket-npu.git
  cd llama.cpp-rockchip-rocket-npu
  ```

  The `rocket-npu` branch contains `ggml/src/ggml-rocket/` and is checked out by default.

- The mainline rocket uAPI header `drm/rocket_accel.h`, plus `libdrm` pkg-config files:

  ```sh
  sudo apt install build-essential cmake git pkg-config libdrm-dev linux-headers-$(uname -r)
  ```

  Debian ships the header under `/usr/src/linux-headers-$(uname -r)/include/uapi/drm/` rather than
  `/usr/include/drm/`. The build checks both locations automatically. If your CMake cannot find it,
  symlink the header from the running kernel's headers:

  ```sh
  sudo ln -s /usr/src/linux-headers-$(uname -r)/include/uapi/drm/rocket_accel.h \
             /usr/include/drm/rocket_accel.h
  ```

- A compiler with C++20 designated-initializer support (GCC 13+ or a recent Clang).
- Access to `/dev/accel/accel0`: run as a user in the node's owning group (on DietPi/Debian usually
  `render`), or use `sudo -E` so `ROCKET_*` environment variables are preserved.

## Build

From the repository root:

```sh
cmake -S . -B build-rocket \
    -DLLAMA_ROCKET=ON \
    -DCMAKE_BUILD_TYPE=Release \
    -DLLAMA_BUILD_SERVER=ON \
    -DLLAMA_BUILD_TOOLS=ON \
    -DGGML_RPC=ON \
    -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
    -DCMAKE_INSTALL_RPATH='$ORIGIN'
cmake --build build-rocket -j"$(nproc)"

./build-rocket/bin/llama-bench --list-devices
```

The configure output should include `Including ROCKET backend` and the build produces
`build-rocket/bin/libggml-rocket.so*`.

Option notes:

- `LLAMA_BUILD_SERVER=ON` and `LLAMA_BUILD_TOOLS=ON` build `llama-server`, `llama-cli`,
  `llama-bench` and the other tools. They default to `ON` in a standalone build; passing them
  explicitly keeps the build reproducible.
- `GGML_RPC=ON` also builds `ggml-rpc-server` and `libggml-rpc.so`. Omit it if you do not need RPC.
- `CMAKE_BUILD_WITH_INSTALL_RPATH=ON` plus `CMAKE_INSTALL_RPATH='$ORIGIN'` sets every executable
  and shared library to look for its sibling `.so` files next to itself. Without it the binaries
  keep an absolute RUNPATH into the original build directory and fail or pick stale libraries
  after being copied elsewhere.

Expected device line:

```text
ROCKET: RK3588 NPU (mainline rocket driver) (7931 MiB, <free> MiB free)
```

`-DLLAMA_ROCKET=ON` is all that is needed to enable the backend.
No `GGML_BACKEND_PATH` environment variable is needed with this in-tree integration; the backend
registers itself at startup. `GGML_BACKEND_PATH` is only for loading an external drop-in
`libggml-rocket.so` built against another ggml host.

## Install (optional)

To replace an existing `/opt/llama.cpp/bin` installation with this build, stop the service first
(otherwise copying over a running executable fails with `Text file busy`), stage a fresh directory,
then swap it in:

```sh
sudo systemctl stop llama-server

sudo rm -rf /opt/llama.cpp/bin.new
sudo mkdir -p /opt/llama.cpp/bin.new
sudo cp -a build-rocket/bin/. /opt/llama.cpp/bin.new/

# keep extras from the old install, if present
for f in LICENSE llama-connect; do
    [ -e "/opt/llama.cpp/bin/$f" ] && sudo cp -a "/opt/llama.cpp/bin/$f" /opt/llama.cpp/bin.new/
done

sudo mv /opt/llama.cpp/bin "/opt/llama.cpp/bin.bak-$(date -u +%Y%m%d-%H%M%S)"
sudo mv /opt/llama.cpp/bin.new /opt/llama.cpp/bin

readelf -d /opt/llama.cpp/bin/llama-server | grep RUNPATH   # expects [$ORIGIN]
ldd /opt/llama.cpp/bin/llama-server | grep -E 'ggml-rocket|libggml'
/opt/llama.cpp/bin/llama-server --version

sudo systemctl start llama-server
```

The deployed files are normally mode 755/644 and remain readable by a service user such as
`llamauser`; adjust ownership only if your setup needs it. To roll back, stop the service and move
the `bin.bak-*` directory back.

## Run

For a quantized GGUF, disable llama.cpp's CPU weight repack with `--repack 0` (`llama-bench`) or
`-nr` / `--no-repack` (`llama-cli`, `llama-server`). With repacking on, quantized weights stay in a
CPU-only `CPU_REPACK` buffer and ggml's scheduler will not offload those ops to Rocket.

> **Important:** repacking is enabled by default. If it is left on for a quantized model, Rocket is
> never engaged: no NPU prefill is submitted, `llama-bench` / `llama-server` run at CPU-repack
> speed only, and the NPU devfreq stays at its minimum frequency. For router presets put
> `no-repack = true` under `[*]` and restart the service — `--no-repack` passed only to the router
> process is not forwarded to the spawned model child.

Models can be a local GGUF passed with `-m /path/model.gguf`, or fetched from Hugging Face by
replacing `-m ...` with `-hf <user>/<model>:<quant>`. For Hugging Face, point `HF_HOME`,
`HF_HUB_CACHE` and `XDG_CACHE_HOME` at a directory with enough free space.

```sh
# Prefill benchmark
./build-rocket/bin/llama-bench -m model-Q8_0.gguf -p 512 -n 0 -t 4 -r 1 --repack 0

# Same shape with every Rocket offload declined, as a CPU fallback baseline
ROCKET_MIN_M=999999 ./build-rocket/bin/llama-bench \
    -m model-Q8_0.gguf -p 512 -n 0 -t 4 -r 1 --repack 0

# Generation (decode stays on the CPU)
./build-rocket/bin/llama-cli -m model-Q8_0.gguf \
    -p "Explain the RK3588 NPU in two sentences." \
    -n 64 -t 4 -nr --single-turn --temp 0 --seed 1
```

### Server

Single model:

```sh
./build-rocket/bin/llama-server -m model-Q8_0.gguf \
    --host 0.0.0.0 --port 8080 -np 1 --jinja --no-repack
```

Router with model presets (`--models-dir` + `--models-preset`):

```ini
version = 1

[*]
threads = 8
parallel = 1
jinja = true
ctx-size = 16384
no-repack = true

[Spark-X2.6]
alias = Spark-X2.6
hf = XHToken/Spark-X2.6-1.7B-GGUF:Q8_0
ctx-size = 32000
```

The router spawns a child `llama-server` per model using the options from the preset. Passing
`--no-repack` only to the router does not add it to the child, so put `no-repack = true` under
`[*]` and restart the router. For example, with the deployed binaries:

```sh
export HF_HOME=/opt/llama.cpp/models
export HF_HUB_CACHE=/opt/llama.cpp/models
export XDG_CACHE_HOME=/opt/llama.cpp/models

/opt/llama.cpp/bin/llama-server \
    --models-max 1 --host 0.0.0.0 --port 11434 \
    --models-dir /opt/llama.cpp/models \
    --models-preset /opt/llama.cpp/llama.ini
```

Check the running child args to confirm `--no-repack` was applied:

```sh
pgrep -af 'llama-server.*--port 0'
```

Notes:

- **Do not use `-ngl` to select or size this backend.** Rocket registers as a
  `GGML_BACKEND_DEVICE_TYPE_ACCEL` device, so llama.cpp always adds it to the context and the
  scheduler decides which ops run on it. `-ngl 0` does not disable Rocket. In this fork, passing
  `-ngl` when no GPU/IGPU backend exists prints a harmless
  `no usable GPU found, --gpu-layers option will be ignored` warning; simply leave `-ngl` unset.
- **Prefill only.** `ROCKET_MIN_M` defaults to 24 rows (and `ROCKET_MIN_M_QUANT` to 48, or 96 for
  repacked weights), so decode steps and very short prompts intentionally stay on the CPU. Use
  `-p 512` or larger when benchmarking NPU prefill. Decode throughput is CPU-bound and follows the
  model's quantization and the board's memory bandwidth. Monitoring tools will therefore show the
  NPU idle during token generation even when offload is working correctly.
- **RAM.** Quantized weights are streamed and dequantized per micro-batch by default, using no RAM
  beyond the mapped GGUF. `ROCKET_QUANT_RESIDENT=auto` or an MB budget keeps an fp16 copy of weights
  in NPU buffers and speeds up prefill, at the cost of roughly 2.4-2.8x the `Q4_K_M` file size in
  RAM. On a shared 8 GiB board, prefer an explicit MB budget or leave it off.
- Pin the NPU devfreq governor for steadier numbers if desired:
  `echo performance | sudo tee /sys/class/devfreq/*npu*/governor`.

## Verify NPU offload and monitor activity

The mainline `rocket` driver has no vendor debugfs load or version interface
(`/sys/kernel/debug/rknpu/` is absent). It still exposes the NPU devfreq node, so offload can be
checked through the spawned process arguments, throughput, and devfreq frequency/transition data.

1. Confirm the server child has `--no-repack`:

   ```sh
   pgrep -af 'llama-server.*--port'
   ```

   Router-spawned children get this flag only when `no-repack = true` is present under `[*]` in the
   preset and the service/router was restarted.

2. Watch the NPU devfreq while sending a prompt long enough to prefill (for example 2000–3000
   tokens):

   ```sh
   watch -n 0.5 'cat /sys/class/devfreq/fdab0000.npu/cur_freq; tail -1 /sys/class/devfreq/fdab0000.npu/trans_stat'
   ```

   With Rocket offload working, `cur_freq` rises from 200 MHz through the available OPP steps (up to
   1000 MHz on RK3588S) and `Total transition` increases; it returns to 200 MHz when the device is
   idle again. The node name may differ on other SoCs — match `/sys/class/devfreq/*npu*`. With
   repacking left on, frequency never leaves the idle step and no transitions are recorded because
   the NPU is never used.

3. Compare against a forced CPU fallback:

   ```sh
   ./build-rocket/bin/llama-bench -m model-Q8_0.gguf -p 512 -n 0 -r 3 --repack 0
   ROCKET_MIN_M=999999 ./build-rocket/bin/llama-bench \
       -m model-Q8_0.gguf -p 512 -n 0 -r 3 --repack 0
   ```

   The first command should be substantially faster. Add `ROCKET_MM_PROFILE=1 ROCKET_LOG_STDERR=1`
   for a per-phase timing breakdown of which matmuls were sent to the NPU.

4. Monitoring with rktop: because `rocket` exports no busy-time counter, rktop estimates NPU load
   from devfreq `trans_stat` residency. Expect 0% at 200 MHz while idle and during decode, with
   non-zero history and higher frequencies during prefill. A flat 0% / 200 MHz graph during a long
   prompt means the work stayed on the CPU — check `--no-repack` first.

## Environment variables

All variables are optional. A set-but-empty variable is treated as unset (see the upstream
[API reference](https://github.com/gregordinary/ggml-rocket/blob/main/API.md) for the full list).

| Variable | Default | Effect |
| --- | --- | --- |
| `ROCKET_DEV` | `/dev/accel/accel0` | DRM accel device path (useful on multi-NPU boards or test rigs). |
| `ROCKET_CHIP` | auto-detect | Force a hardware profile: `rk3588` or `rk3576`. Mainly for bring-up or off-device testing; unknown names fall back to `rk3588` with a warning. |
| `ROCKET_MIN_M` | `24` | Minimum `M` rows before an unquantized `MUL_MAT` is offloaded. Raise to keep more work on the CPU; lower toward 4 to offload smaller batches. |
| `ROCKET_MIN_M_QUANT` | `48` (`96` repacked) | Minimum rows before a quantized `MUL_MAT` is offloaded, never below `ROCKET_MIN_M`. |
| `ROCKET_CACHE_MB` | `2048` | Resident packed-weight budget in MB (`0` = unlimited). Lower it if resident weights exhaust memory. |
| `ROCKET_QUANT_RESIDENT` | off | Hold a dequantized fp16 copy of quantized weights on the NPU. `auto` sizes the budget from free RAM; `<N>` caps it at `N` MB; `1` uses `ROCKET_CACHE_MB`. |
| `ROCKET_F16_RESIDENT` | off | Hold F16 weights resident at any `K` (`auto` or MB budget, same syntax as above). |
| `ROCKET_N_THREADS` | `5` | Number of NPU workers (1-8), each with its own device file descriptor. `6` helps the native-quant MoE and large resident F16 routes. |
| `ROCKET_MOE` | unset | Unset: auto-claim MoE expert stacks that fit the budget/row rules; `0` disables MoE offload; `1` claims every supported `MUL_MAT_ID`. |
| `ROCKET_MOE_MIN_TOKENS` | `128` | Minimum token count before MoE expert stacks are offloaded. Never below `ROCKET_MIN_M`; raise it to keep short prompts on the CPU. |
| `ROCKET_FLASH_ATTN` | on | Offload `FLASH_ATTN_EXT` to the NPU (`0` disables). Default starts at `n_kv >= 1024`; see `ROCKET_FLASH_ATTN_MIN_KV`. |
| `ROCKET_FLASH_ATTN_MIN_KV` | `1024` | Minimum KV length before `FLASH_ATTN_EXT` is offloaded. |
| `ROCKET_FLASH_ATTN_MIN_T` | `16` | Minimum token count before `FLASH_ATTN_EXT` is offloaded; keeps decode on the CPU. |
| `ROCKET_INT8` / `ROCKET_INT4` / `ROCKET_BF16` | off | Opt-in narrower/exact matmul routes. Leave off for the normal fp16 prefill route. |
| `ROCKET_MM_PROFILE` | off | Print a per-phase matmul timing breakdown at exit. Leave off for timed runs. |
| `ROCKET_DEBUG` | off | Print debug traces (fusion groups and other decisions). |
| `ROCKET_LOG_STDERR` | off | Copy the `librocketnpu` channel to stderr even when the host silences its ggml logger (useful with `llama-bench`). |

## Measured on NanoPi R6S

Conditions: FriendlyElec NanoPi R6S (RK3588S), kernel `7.3.8-edge-rockchip64`, DietPi / Debian 13,
7.9 GiB RAM, `-t 4`, single run (`-r 1`), `--repack 0`. CPU baseline is the same binary with
`ROCKET_MIN_M=999999` declining every offload. These are smoke-test numbers, not tuned benchmarks.

| Model | Test | Rocket | CPU fallback | Speedup |
| --- | --- | ---: | ---: | ---: |
| Spark-X2.6-1.7B Q8_0 | `pp512` | 62.57 t/s | 21.15 t/s | 3.0x |
| Spark-X2.6-1.7B Q8_0 | `pp1024` | 57.19 t/s | 20.86 t/s | 2.7x |
| LFM3-1.7B Q4_K_M | `pp512` | 59.76 t/s | 27.03 t/s | 2.2x |

A short greedy completion (`--temp 0 --seed 1`) produced identical text on Rocket and CPU.
Generation speed was ~3.4-3.6 t/s on both, as expected since decode stays on the CPU.

Server validation on the same board (`LFM3-1.7B Q8_0`, 3000-token prompt, router-spawned
`llama-server`):

| Configuration | Prefill | NPU devfreq | Notes |
| --- | ---: | --- | --- |
| Preset without `no-repack` (default repack) | 50–76 t/s | stays at 200 MHz, no new transitions | CPU `CPU_REPACK` only; NPU not engaged |
| `no-repack = true` under `[*]` | 93–96 t/s | scales through 200–1000 MHz, transitions increase | Rocket prefill offload active |

The corresponding `pp512` `llama-bench` runs measured ~94 t/s with `--repack 0` versus ~25 t/s
with `ROCKET_MIN_M=999999 --repack 0` on the same unit.

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `CMake Error ... LLAMA_RKNPU2 / GGML_RKNPU2 were removed ...` | old vendor option passed or cached | drop `-DLLAMA_RKNPU2` / `-DGGML_RKNPU2`, use `-DLLAMA_ROCKET=ON`, and configure in a fresh build directory |
| `drm/rocket_accel.h not found` at configure time | missing kernel headers / libdrm-dev | install `linux-headers-$(uname -r)` and `libdrm-dev`, or symlink the header as shown above |
| `fatal error: drm/rocket_accel.h: No such file` during compile | header absent from include path | verify the symlink/copy into `/usr/include/drm`, then reconfigure |
| `no usable GPU found, --gpu-layers ...` warning | explicit `-ngl` given, Rocket is an ACCEL device | omit `-ngl`; `-ngl 0` does not disable Rocket |
| Ops still run on CPU | quantized model repacked, prompt too short, or `ROCKET_MIN_M` too high | pass `--repack 0` / `-nr`; use `-p 512`+; inspect with `ROCKET_MM_PROFILE=1 ROCKET_LOG_STDERR=1` |
| `Permission denied` opening `/dev/accel/accel0` | user not in the node's group | add user to the owning group (e.g. `render`) and re-login, or run with `sudo -E` |
| `ROCKET` route not used despite large prompt | CPU repack is enabled for quantized weights | `--repack 0` for `llama-bench`, `-nr` for `llama-cli`/`llama-server` |
| `llama-server` child args lack `--no-repack` | `no-repack = true` missing from preset `[*]`, or service not restarted | add it under `[*]` in the preset, restart the service/router, verify with `pgrep -af 'llama-server.*--port'` |
| Router-spawned server still repacks | `no-repack` set only on router, not in preset | add `no-repack = true` under `[*]` in the preset and restart the router |
| NPU panel in rktop stays 0% / 200 MHz while chatting | decode (`M = 1`) is intentionally CPU-only; NPU is used only for prefill | expected; verify with a long prompt/prefill (`-p 512`+), and check `--no-repack` if prefill also shows no activity |
| NPU frequency stays at 200 MHz during prefill | repack still enabled, prompt below offload threshold, or throughput too brief for `simple_ondemand` to step | confirm child args and `trans_stat`; try `llama-bench -p 512 -r 3 --repack 0` or a 2000+ token prompt |
| `Text file busy` copying into `/opt/llama.cpp/bin` | old service still running | stop `llama-server`, stage in a new directory, and swap it in |
| Deployed binaries fail to find `libggml-rocket.so` | RUNPATH still points at the build directory | rebuild with `-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_INSTALL_RPATH='$ORIGIN'` |
| Out-of-memory or heavy swapping | resident fp16 copy enabled on a shared board | leave `ROCKET_QUANT_RESIDENT` unset or set an MB budget |
| No `ROCKET` device listed | backend not compiled in | configure with `-DLLAMA_ROCKET=ON`; confirm configure output includes `Including ROCKET backend` |

## Licensing

`ggml-rocket` and `rocket-userspace` are MIT-licensed. Their `LICENSE` files and
`ggml-rocket/THIRD_PARTY_NOTICES` are vendored with the sources and added to the repository's
embedded third-party license list. Pinned upstream commits are recorded in
`ggml/src/ggml-rocket/CMakeLists.txt` and `ggml/src/ggml-rocket/README.md`.
