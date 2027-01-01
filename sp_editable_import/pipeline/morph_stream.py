# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the UE 5.4 GPU morph data in a cooked skeletal mesh LOD."""

import math
import struct

from sp_index import check


# FMorphTargetVertexInfoBuffers::InitMorphResources and MorphTargets.usf.
_BATCH_HEADER = struct.Struct("<III3iI3i")
_BATCH_SIZE = 64
_GPU_READ_PADDING = bytes(12)
_COMPONENT_LIMITS = ((-134217728, 134217720),) * 3 + ((-32768, 32767),) * 3


def _read_array(reader, stride, end):
    check(reader.p + 4 <= end, "truncated GPU morph array count")
    size = reader.i() * stride
    check(reader.p + size <= end, "GPU morph array leaves the LOD stream")
    return reader.skip(size)


def _read_batch(payload, index, expected_offset, data_end, vertices, last_vertex):
    header = _BATCH_HEADER.unpack_from(payload, index * _BATCH_HEADER.size)
    offset, packed_sizes, index_min, *components = header
    position_min = components[:3]
    tangent_sizes = components[3]
    tangent_min = components[4:]
    count = packed_sizes >> 21
    has_tangents = bool(packed_sizes & (1 << 20))
    bits = tuple((packed_sizes >> shift) & 31 for shift in (0, 5, 10, 15))
    tangent_bits = tuple((tangent_sizes >> shift) & 31 for shift in (0, 5, 10))
    check(0 < count <= _BATCH_SIZE and offset == expected_offset,
          f"invalid GPU morph batch {index} element count or data offset")
    check(max(bits[1:]) <= 28 and tangent_sizes < (1 << 15) and max(tangent_bits) <= 16,
          f"invalid GPU morph batch {index} bit widths")
    check(has_tangents or not any((*tangent_bits, *tangent_min)),
          f"invalid GPU morph batch {index} tangent header")
    widths = bits + tangent_bits
    end = offset + ((count * sum(widths) + 31) // 32) * 4
    check(end <= data_end, f"GPU morph batch {index} data leaves its buffer")
    data = int.from_bytes(payload[offset:end], "little")
    masks = tuple((1 << width) - 1 for width in widths)
    minima = (*position_min, *tangent_min)
    rows = []
    for local_index in range(count):
        vertex = index_min + local_index + (data & masks[0])
        data >>= widths[0]
        check(last_vertex <= vertex < vertices, f"invalid GPU morph vertex {vertex} in batch {index}")
        last_vertex = vertex
        delta = []
        for width, mask, minimum, (low, high) in zip(widths[1:], masks[1:], minima, _COMPONENT_LIMITS):
            value = minimum + (data & mask)
            check(low <= value <= high, f"GPU morph delta out of range in batch {index}")
            delta.append(value)
            data >>= width
        check(any(delta), f"unexpected zero GPU morph delta in batch {index}")
        rows.append((vertex, *delta))
    check(data == 0, f"nonzero GPU morph batch {index} word padding")
    return rows, end, last_vertex


def read_morph_stream(reader, vertices, end):
    """Return the buffer's metadata and verified quantized deltas in morph order.

    Each delta is (render vertex, position XYZ, tangent Z XYZ) with the six
    components stored as integers before multiplication by their precisions.
    """
    start = reader.p
    payload = _read_array(reader, 4, end)
    minimums = _read_array(reader, 16, end)
    maximums = _read_array(reader, 16, end)
    batch_starts = _read_array(reader, 4, end)
    batch_counts = _read_array(reader, 4, end)
    check(reader.p + 12 <= end, "truncated GPU morph metadata")
    total_batches, position_precision, tangent_z_precision = reader.f("Iff")
    morph_count = len(batch_counts) // 4
    check(morph_count > 0 and len(batch_starts) == len(batch_counts)
          and len(minimums) == len(maximums) == morph_count * 16, "GPU morph array counts disagree")
    check(math.isfinite(position_precision) and position_precision > 0 and tangent_z_precision == 1 / 2048,
          "invalid GPU morph quantization precision")

    expected_offset = total_batches * _BATCH_HEADER.size
    data_end = len(payload) - len(_GPU_READ_PADDING) if total_batches else 0
    check((not payload and not total_batches)
          or (0 < expected_offset <= data_end and payload[data_end:] == _GPU_READ_PADDING),
          "invalid GPU morph buffer length or trailing padding")
    morphs = []
    next_batch = 0
    for morph_index in range(morph_count):
        minimum = struct.unpack_from("<4f", minimums, morph_index * 16)
        maximum = struct.unpack_from("<4f", maximums, morph_index * 16)
        batch_start = struct.unpack_from("<I", batch_starts, morph_index * 4)[0]
        batch_count = struct.unpack_from("<I", batch_counts, morph_index * 4)[0]
        check(all(math.isfinite(lo) and math.isfinite(hi) and lo <= hi for lo, hi in zip(minimum, maximum)),
              f"invalid GPU morph bounds for morph {morph_index}")
        check(batch_start == next_batch and batch_start + batch_count <= total_batches,
              f"invalid GPU morph batch range for morph {morph_index}")
        next_batch += batch_count
        deltas = []
        last_vertex = -1
        for batch_index in range(batch_start, next_batch):
            rows, expected_offset, last_vertex = _read_batch(
                payload, batch_index, expected_offset, data_end, vertices, last_vertex)
            check(batch_index == next_batch - 1 or len(rows) == _BATCH_SIZE,
                  f"incomplete GPU morph batch {batch_index} before final batch")
            deltas.extend(rows)
        morphs.append(dict(batch_start=batch_start, batch_count=batch_count, delta_count=len(deltas),
                           vertex_range=(deltas[0][0], last_vertex) if deltas else None,
                           minimum=minimum, maximum=maximum, quantized_deltas=deltas))
    check(next_batch == total_batches and expected_offset == data_end,
          "extra or missing GPU morph batches or bitstream data")
    return dict(offset=start, end=reader.p, payload_offset=start + 4, payload_bytes=len(payload),
                morph_count=morph_count, total_batches=total_batches, position_precision=position_precision,
                tangent_z_precision=tangent_z_precision, morphs=morphs)
