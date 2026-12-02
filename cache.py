# Буферний кеш: алгоритм LRU з двома сегментами

from disk import buffer_name


def show_list(sectors):
    names = []
    for s in sectors:
        names.append(buffer_name(s))
    return "[" + ", ".join(names) + "]"


class Cache:
    def __init__(self, total, right_max):
        self.right_max = right_max
        self.free = total
        self.left = []
        self.right = []
        self.dirty = []

    def find(self, sector):
        return sector in self.left or sector in self.right

    def hit(self, sector):
        if sector in self.right:
            self.right.remove(sector)
        else:
            self.left.remove(sector)
            if len(self.right) >= self.right_max:
                self.left.insert(0, self.right.pop())
        self.right.insert(0, sector)

    def add(self, sector):
        self.left.insert(0, sector)

    def set_dirty(self, sector):
        if sector not in self.dirty:
            self.dirty.append(sector)

    def remove_last(self):
        if len(self.left) > 0:
            sector = self.left.pop()
        elif len(self.right) > 0:
            sector = self.right.pop()
        else:
            return None, False
        was_dirty = sector in self.dirty
        if was_dirty:
            self.dirty.remove(sector)
        return sector, was_dirty

    def get_free_buffer(self):
        if self.free > 0:
            self.free = self.free - 1
            return None, False
        return self.remove_last()

    def show(self):
        return "List 1 " + show_list(self.left) + " | List 2 " + show_list(self.right)
