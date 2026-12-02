# Алгоритми планування введення-виведення для жорсткого диска.

import config
from disk import seek


def by_sector(request):
    return request.sector


def show_list(requests):
    text = []
    for r in requests:
        text.append(r.short())
    return "[" + ", ".join(text) + "]"


class FIFO:
    name = "FIFO"

    def __init__(self):
        self.queue = []

    def add(self, request):
        self.queue.append(request)

    def has_requests(self):
        return len(self.queue) > 0

    def get_next(self, current_track):
        request = self.queue.pop(0)
        return request, "oldest request in queue"

    def show(self):
        return show_list(self.queue)


class LOOK:
    name = "LOOK"

    def __init__(self):
        self.queue = []
        self.direction = 1
        self.last_sector = 0
        self.same_track_count = 0
        self.skipped = []

    def add(self, request):
        i = 0
        while i < len(self.queue) and self.queue[i].sector <= request.sector:
            i = i + 1
        self.queue.insert(i, request)

    def has_requests(self):
        return len(self.queue) > 0

    def can_send(self, request, current_track):
        if request.track == current_track and self.same_track_count >= config.LOOK_MAX_SAME_TRACK:
            self.skipped.append(request)
            return False
        return True

    def find_in_direction(self, current_track):
        if self.direction == 1:
            for request in self.queue:
                if request.sector >= self.last_sector and self.can_send(request, current_track):
                    return request
        else:
            for request in reversed(self.queue):
                if request.sector <= self.last_sector and self.can_send(request, current_track):
                    return request
        return None

    def get_next(self, current_track):
        self.skipped = []
        request = self.find_in_direction(current_track)
        if self.direction == 1:
            dir_text = "increasing"
        else:
            dir_text = "decreasing"
        if request is not None:
            reason = "next buffer for current direction (" + dir_text + " sectors)"
        else:
            first = self.queue[0]
            last = self.queue[-1]
            time_first = seek(current_track, first.track)[0]
            time_last = seek(current_track, last.track)[0]
            if time_first < time_last:
                request = first
                self.direction = 1
                reason = "no requests for current direction, fastest move is to the first request in queue, new direction: increasing"
            else:
                request = last
                self.direction = -1
                reason = "no requests for current direction, fastest move is to the last request in queue, new direction: decreasing"
            self.same_track_count = 0
        if len(self.skipped) > 0:
            reason = reason + "; too many requests for one track, skipped " + show_list(self.skipped)
        self.queue.remove(request)
        if request.track == current_track:
            self.same_track_count = self.same_track_count + 1
        else:
            self.same_track_count = 1
        self.last_sector = request.sector
        return request, reason

    def show(self):
        return show_list(self.queue)

class FLOOK:
    name = "FLOOK"

    def __init__(self):
        self.active = []
        self.waiting = []

    def add(self, request):
        self.waiting.append(request)

    def has_requests(self):
        return len(self.active) > 0 or len(self.waiting) > 0

    def get_next(self, current_track):
        reason = ""
        if len(self.active) == 0:
            self.active = self.waiting
            self.waiting = []
            self.active.sort(key=by_sector)
            reason = "current queue is empty, queues were swapped; "
        request = None
        for r in self.active:
            if r.track >= current_track:
                request = r
                break
        if request is not None:
            reason = reason + "next buffer from current track in direction of increasing sectors"
        else:
            request = self.active[0]
            reason = reason + "no requests from current track, first buffer in queue (fastest move)"
        self.active.remove(request)
        return request, reason

    def show(self):
        return "current " + show_list(self.active) + ", new " + show_list(self.waiting)
