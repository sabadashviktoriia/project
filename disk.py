import config


def buffer_name(sector):
    return "(" + str(sector // config.SECTORS_PER_TRACK) + ":" + str(sector) + ")"


class Request:
    def __init__(self, process, op, sector):
        self.process = process
        self.op = op
        self.sector = sector
        self.track = sector // config.SECTORS_PER_TRACK
        self.waiters = []
        self.next_request = None

    def short(self):
        if self.process is None:
            who = "-"
        else:
            who = self.process.name
        return who + ":" + self.op + buffer_name(self.sector)

def seek(from_track, to_track):
    direct = abs(to_track - from_track) * config.TRACK_MOVE_TIME
    via_first = config.EDGE_MOVE_TIME + to_track * config.TRACK_MOVE_TIME
    via_last = config.EDGE_MOVE_TIME + (config.TRACKS - 1 - to_track) * config.TRACK_MOVE_TIME
    best = direct
    way = "direct move"
    if via_first < best:
        best = via_first
        way = "move through the first track"
    if via_last < best:
        best = via_last
        way = "move through the last track"
    return best, way


class Disk:
    def __init__(self):
        self.track = config.START_TRACK
        self.request = None
        self.end_time = 0
        self.total_seek = 0
        self.count = 0

    def is_busy(self):
        return self.request is not None

    def start(self, request, time):
        seek_time, way = seek(self.track, request.track)
        self.request = request
        self.end_time = time + seek_time + config.AVG_LATENCY + config.SECTOR_TIME
        self.track = request.track
        self.total_seek = self.total_seek + seek_time
        self.count = self.count + 1
        return seek_time, way

    def finish(self):
        request = self.request
        self.request = None
        return request
