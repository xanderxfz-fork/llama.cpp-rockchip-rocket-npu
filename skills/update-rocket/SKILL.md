---
name: update-rocket
description: Update the vendored ggml-rocket and rocket-userspace sources in ggml/src/ggml-rocket to fresh upstream commits, verify the Rocket backend builds, and commit the update.
---

# Update vendored Rocket dependencies

The mainline Rocket NPU backend vendors two MIT-licensed upstream projects under
`ggml/src/ggml-rocket/`:

- `gregordinary/ggml-rocket`: `LICENSE`, `THIRD_PARTY_NOTICES`, `ggml-rocket.cpp`,
  `ggml-rocket.h`, `rocket_raii.h`
- `gregordinary/rocket-userspace`: `rocket-userspace/{LICENSE,include/,src/}`

The pinned commits live in `ggml/src/ggml-rocket/README.md` (full hashes) and in the
header comment of `ggml/src/ggml-rocket/CMakeLists.txt` (12-char hashes). The local
`CMakeLists.txt` and `README.md` are llama.cpp integration files, not upstream copies.

## Steps

1. Check the worktree is clean before touching the vendored tree. If there are local
   modifications under `ggml/src/ggml-rocket/`, stop and let the user decide how to keep
   them:

   ```sh
   git status --short -- ggml/src/ggml-rocket
   ```

2. Run the update helper. It resolves the latest upstream commits (or explicit refs),
   downloads the exact commits, replaces the vendored files, deletes files removed
   upstream, checks `ROCKETNPU_SOURCES` in `ggml/src/ggml-rocket/CMakeLists.txt` against
   upstream's source list, and updates the pinned hashes:

   ```sh
   python3 skills/update-rocket/update_rocket.py
   ```

   To pin a specific branch, tag or commit instead of `main`, pass
   `--ggml-rocket-ref REF` and/or `--rocket-userspace-ref REF`.

   If the script reports that upstream's source list and `src/*.c` disagree, inspect
   `rocket-userspace/CMakeLists.txt` upstream and update `ROCKETNPU_SOURCES` by hand.

3. Review the change:

   ```sh
   git status --short
   git diff --stat
   git diff -- ggml/src/ggml-rocket/CMakeLists.txt ggml/src/ggml-rocket/README.md
   ```

   - Check the new upstream commits and source diff. Release notes are in upstream
     `README.md` / `API.md`; if new environment variables or features are documented in
     upstream `API.md`, update `docs/rocket.md` in the same change only when the fork's
     documented behavior actually changed.
   - Make sure no local llama.cpp-specific edits were accidentally replaced. If merge
     conflicts with intentional local patches are needed, re-apply them and note them in
     the commit message.
   - Do not commit build directories or temporary files.

4. Build the backend on a Rocket-capable host (needs `drm/rocket_accel.h` and `libdrm`):

   ```sh
   cmake -S . -B build-rocket -DLLAMA_ROCKET=ON -DCMAKE_BUILD_TYPE=Release \
       -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TOOLS=ON
   cmake --build build-rocket --target ggml-rocket llama-bench -j"$(nproc)"
   ```

   If the board and `/dev/accel/accel0` are available, smoke-test:

   ```sh
   ./build-rocket/bin/llama-bench --list-devices
   ```

   On a host without the kernel header or NPU, at least finish the configure+build and
   state what could not be run.

5. Commit only after the user confirms. Show the diff summary and proposed message first.
   Stage only the Rocket update files:

   ```sh
   git add ggml/src/ggml-rocket
   git commit -m "rocket: update vendored ggml-rocket and rocket-userspace" \
       -m "Bump ggml-rocket to <new-ggml-sha> and rocket-userspace to <new-ru-sha>." \
       -m "Assisted-by: <assistant name>"
   ```

   Use `Assisted-by:` (never `Co-authored-by:`). Do not push unless the user explicitly
   asks for it. If there is nothing to update (both pins already match upstream `main`),
   say so and do not create an empty commit.
