"""Placement policy for Creative Studio's two-GPU Nemotron adapter."""

import sys

GIB = 1024**3


def check_windows_commit(minimum_gib):
    if sys.platform != 'win32':
        return
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [('length', ctypes.c_uint32), ('memory_load', ctypes.c_uint32),
                    *((name, ctypes.c_uint64) for name in (
                        'total_physical', 'available_physical', 'total_pagefile', 'available_pagefile',
                        'total_virtual', 'available_virtual', 'available_extended_virtual'))]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        available = status.available_pagefile / GIB
        if available < minimum_gib:
            raise RuntimeError(f'Windows has {available:.1f} GiB of virtual-memory headroom. '
                               f'Nemotron needs about {minimum_gib:g} GiB free at this stage. '
                               'Close other memory-heavy apps or choose a smaller image model.')


def split_layers(sizes, primary_bytes, available):
    primary, secondary = available
    total, used = sum(sizes), 0
    options = []
    for boundary, size in enumerate(sizes[:-1], 1):
        used += size
        if used + primary_bytes <= primary and total - used <= secondary:
            # Keep as many layers as possible on the preferred card.
            options.append(boundary)
    if not options:
        raise RuntimeError('Not enough free VRAM across the selected two GPUs for Nemotron at this size. '
                           'Free GPU memory, reduce image resolution, or choose a smaller model.')
    return options[-1]


def image_token_logits(vision_head, hidden, codebook_size):
    # The installed loader has already removed the text vocabulary from this head.
    logits = vision_head(hidden)
    if logits.shape[-1] != codebook_size:
        raise RuntimeError('Nemotron returned an incomplete image-token vocabulary. Repair the Nemotron model and retry.')
    return logits.float()
