"""Simple noise functions for Charter & Cinders.

We use "value noise": random numbers are placed on a coarse grid and the
spaces in between are smoothly blended. Stacking a few layers of this at
different sizes (called "octaves") gives natural-looking shapes.

Everything uses numpy and a seeded random generator, so the same seed
always produces the same noise.
"""

import numpy as np


def _smooth(t):
    """Smoothstep curve: makes the blend between grid points gentle."""
    return t * t * (3.0 - 2.0 * t)


def value_noise(rng, height, width, cell_size):
    """One layer of value noise, with features roughly ``cell_size`` tiles wide.

    Returns an array of shape (height, width) with values between 0 and 1.
    """
    cell_size = max(1.0, float(cell_size))
    grid_h = int(np.ceil(height / cell_size)) + 2
    grid_w = int(np.ceil(width / cell_size)) + 2
    grid = rng.random((grid_h, grid_w))

    # Where each tile sits between the grid points.
    ys = np.arange(height) / cell_size
    xs = np.arange(width) / cell_size
    y0 = np.floor(ys).astype(int)
    x0 = np.floor(xs).astype(int)
    fy = _smooth(ys - y0)[:, None]
    fx = _smooth(xs - x0)[None, :]

    top = grid[y0][:, x0] * (1 - fx) + grid[y0][:, x0 + 1] * fx
    bottom = grid[y0 + 1][:, x0] * (1 - fx) + grid[y0 + 1][:, x0 + 1] * fx
    return top * (1 - fy) + bottom * fy


def fractal_noise(rng, height, width, cell_size, octaves=4, persistence=0.5):
    """Several layers of value noise added together, giving fine detail.

    Returns an array of shape (height, width) with values between 0 and 1.
    """
    total = np.zeros((height, width))
    amplitude = 1.0
    amplitude_sum = 0.0
    for octave in range(octaves):
        size = cell_size / (2 ** octave)
        total += amplitude * value_noise(rng, height, width, size)
        amplitude_sum += amplitude
        amplitude *= persistence
    return total / amplitude_sum


def stretch(values):
    """Rescale an array so its smallest value becomes 0 and its largest 1."""
    low = values.min()
    high = values.max()
    if high - low < 1e-9:
        return np.zeros_like(values)
    return (values - low) / (high - low)
