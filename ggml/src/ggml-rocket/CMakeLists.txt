# ggml-rocket: ggml backend for Rockchip RK3588(S) NPUs through the mainline
# `rocket` DRM-accel driver.
#
# Vendored from:
#   https://github.com/gregordinary/ggml-rocket       (MIT, commit 320772147108)
#   https://github.com/gregordinary/rocket-userspace  (MIT, commit 12254e48d965)
#
# This backend emits NPU register programs in userspace and submits them via
# the mainline rocket uAPI (/dev/accel/accel0). It offloads MUL_MAT, MUL_MAT_ID
# and FLASH_ATTN_EXT to the NPU; the rest of the graph runs on the CPU backend.

find_package(Threads REQUIRED)
find_package(PkgConfig REQUIRED)
pkg_check_modules(DRM REQUIRED libdrm)

include(CheckIncludeFile)
set(CMAKE_REQUIRED_INCLUDES ${DRM_INCLUDE_DIRS})
check_include_file("drm/rocket_accel.h" HAVE_DRM_ROCKET_ACCEL_H)
if (NOT HAVE_DRM_ROCKET_ACCEL_H)
    # Debian's linux-headers package ships the uAPI header under /usr/src, not
    # /usr/include. Pick it up from there when the running kernel has it.
    execute_process(COMMAND uname -r OUTPUT_VARIABLE _rocket_kernel_release
                    OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    foreach (_rocket_uapi_dir
            "/usr/src/linux-headers-${_rocket_kernel_release}/include/uapi"
            "/lib/modules/${_rocket_kernel_release}/build/include/uapi")
        if (EXISTS "${_rocket_uapi_dir}/drm/rocket_accel.h")
            list(APPEND DRM_INCLUDE_DIRS "${_rocket_uapi_dir}")
            set(CMAKE_REQUIRED_INCLUDES ${DRM_INCLUDE_DIRS})
            check_include_file("drm/rocket_accel.h" HAVE_DRM_ROCKET_ACCEL_H)
            if (HAVE_DRM_ROCKET_ACCEL_H)
                break()
            endif()
        endif()
    endforeach()
endif()
unset(CMAKE_REQUIRED_INCLUDES)
if (NOT HAVE_DRM_ROCKET_ACCEL_H)
    message(FATAL_ERROR
        "drm/rocket_accel.h not found. Build with the mainline rocket driver's uAPI "
        "header installed (linux-headers-$(uname -r) / libdrm-dev).")
endif()

set(ROCKETNPU_DIR "${CMAKE_CURRENT_SOURCE_DIR}/rocket-userspace")

set(ROCKETNPU_SOURCES
    ${ROCKETNPU_DIR}/src/rocket_log.c
    ${ROCKETNPU_DIR}/src/rocket_sysfs.c
    ${ROCKETNPU_DIR}/src/rocket_busy_poll.c
    ${ROCKETNPU_DIR}/src/rocket_fence_watch.c
    ${ROCKETNPU_DIR}/src/rocket_hw_profile.c
    ${ROCKETNPU_DIR}/src/rocket_driver_name.c
    ${ROCKETNPU_DIR}/src/npu_regcmd.c
    ${ROCKETNPU_DIR}/src/npu_regcmd_rk3576.c
    ${ROCKETNPU_DIR}/src/rocket_chain.c
    ${ROCKETNPU_DIR}/src/rocket_fanout.c
    ${ROCKETNPU_DIR}/src/rocket_op.c
    ${ROCKETNPU_DIR}/src/rocket_matmul.c
    ${ROCKETNPU_DIR}/src/rocket_matmul_rk3576.c
    ${ROCKETNPU_DIR}/src/rocket_rk3576_cube_pack.c
    ${ROCKETNPU_DIR}/src/rocket_conv2d_rk3576.c
    ${ROCKETNPU_DIR}/src/rocket_conv.c
    ${ROCKETNPU_DIR}/src/rocket_conv_transpose.c
    ${ROCKETNPU_DIR}/src/rocket_conv_resident.c
    ${ROCKETNPU_DIR}/src/rocket_resize.c
    ${ROCKETNPU_DIR}/src/rocket_pool.c
    ${ROCKETNPU_DIR}/src/rocket_pool_rk3576.c
    ${ROCKETNPU_DIR}/src/rocket_lut_rk3576.c
    ${ROCKETNPU_DIR}/src/rocket_reduce.c
    ${ROCKETNPU_DIR}/src/rocket_norm.c
    ${ROCKETNPU_DIR}/src/rocket_normvision.c
    ${ROCKETNPU_DIR}/src/rocket_ffn.c
    ${ROCKETNPU_DIR}/src/rocket_softmax.c
    ${ROCKETNPU_DIR}/src/rocket_attn.c
    ${ROCKETNPU_DIR}/src/rocket_encoder.c
    ${ROCKETNPU_DIR}/src/rocket_siglip_encoder.c
    ${ROCKETNPU_DIR}/src/rocket_sam_encoder.c
    ${ROCKETNPU_DIR}/src/rocket_modernbert_encoder.c
    ${ROCKETNPU_DIR}/src/rocket_activation.c
    ${ROCKETNPU_DIR}/src/rocket_matmul_mt.c
    ${ROCKETNPU_DIR}/src/rocket_bf16_stream.c
    ${ROCKETNPU_DIR}/src/rocket_prepacked.c
    ${ROCKETNPU_DIR}/src/rocket_prepacked_int8.c
    ${ROCKETNPU_DIR}/src/rocket_prepacked_int4.c
    ${ROCKETNPU_DIR}/src/rocket_affinity.c
    ${ROCKETNPU_DIR}/src/rocket_npu.c
)

add_library(rocket-userspace STATIC ${ROCKETNPU_SOURCES})
set_target_properties(rocket-userspace PROPERTIES
    POSITION_INDEPENDENT_CODE ON
    C_STANDARD 11
    C_STANDARD_REQUIRED ON
)
target_include_directories(rocket-userspace
    PUBLIC  ${ROCKETNPU_DIR}/include
    PRIVATE ${DRM_INCLUDE_DIRS}
)
target_compile_definitions(rocket-userspace PRIVATE
    ROCKETNPU_DRIVER_NAME="mainline rocket driver"
)
if (CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(rocket-userspace PRIVATE -O3 -Wall -Wextra ${DRM_CFLAGS_OTHER})
endif()
target_link_libraries(rocket-userspace
    PUBLIC  Threads::Threads m
    PRIVATE ${DRM_LIBRARIES}
)

ggml_add_backend_library(ggml-rocket ggml-rocket.cpp)
set_target_properties(ggml-rocket PROPERTIES
    CXX_STANDARD 20
    CXX_STANDARD_REQUIRED ON
)
target_include_directories(ggml-rocket PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(ggml-rocket PRIVATE
    rocket-userspace
    Threads::Threads
    ${DRM_LIBRARIES}
    m
)
if (CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    target_compile_options(ggml-rocket PRIVATE -O3)
endif()

if (COMMAND license_add_file)
    license_add_file("ggml-rocket" "${CMAKE_CURRENT_SOURCE_DIR}/LICENSE")
    license_add_file("ggml-rocket third-party notices" "${CMAKE_CURRENT_SOURCE_DIR}/THIRD_PARTY_NOTICES")
    license_add_file("rocket-userspace" "${ROCKETNPU_DIR}/LICENSE")
endif()
