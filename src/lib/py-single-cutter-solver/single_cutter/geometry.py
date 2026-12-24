"""Integer cells and rectangles with exclusive upper bounds."""
from dataclasses import dataclass
from itertools import product

type Point = tuple[int, int]


@dataclass(frozen=True, order=True, slots=True)
class Rectangle:
    x0: int
    y0: int
    x1: int
    y1: int

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Empty rectangle")

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0

    @property
    def area(self):
        return self.width * self.height

    def cells(self):
        return product(range(self.x0, self.x1), range(self.y0, self.y1))

    def transpose(self):
        return Rectangle(self.y0, self.x0, self.y1, self.x1)

    def adjacent(self, other):
        return (
            (self.x1 == other.x0 or other.x1 == self.x0)
            and max(self.y0, other.y0) < min(self.y1, other.y1)
        ) or (
            (self.y1 == other.y0 or other.y1 == self.y0)
            and max(self.x0, other.x0) < min(self.x1, other.x1)
        )


type Partition = tuple[Rectangle, ...]
