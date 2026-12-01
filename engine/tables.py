"""Small interpolation helpers. Pure Python, no dependencies."""

from bisect import bisect_right


def interp1d(xs, ys, x):
    """Linear interpolation, clamped to the ends of the table."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x)
    x0, x1 = xs[i - 1], xs[i]
    t = (x - x0) / (x1 - x0)
    return ys[i - 1] + t * (ys[i] - ys[i - 1])


class Table2D:
    """A map indexed by RPM (rows) and load (columns), like an ECU table.

    values[row][col] where row follows rpm_axis and col follows load_axis.
    This is the object the fuel/ignition map editor will change later.
    """

    def __init__(self, rpm_axis, load_axis, values):
        if len(values) != len(rpm_axis):
            raise ValueError("table needs one row per RPM breakpoint")
        for row in values:
            if len(row) != len(load_axis):
                raise ValueError("every row needs one value per load breakpoint")
        self.rpm_axis = [float(x) for x in rpm_axis]
        self.load_axis = [float(x) for x in load_axis]
        self.values = [[float(v) for v in row] for row in values]

    def lookup(self, rpm, load):
        # Interpolate across load in every row, then down the RPM axis.
        column = [interp1d(self.load_axis, row, load) for row in self.values]
        return interp1d(self.rpm_axis, column, rpm)

    def set_cell(self, row, col, value):
        self.values[row][col] = float(value)

    def copy(self):
        return Table2D(self.rpm_axis, self.load_axis, self.values)
