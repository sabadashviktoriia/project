# Моделювання роботи системи

import config
from cache import Cache
from disk import Disk, Request, buffer_name
from scheduler import FIFO, LOOK, FLOOK
from process import Process
from scenario import SCENARIO


class System:
    def __init__(self, scheduler):
        self.time = 0
        self.scheduler = scheduler
        self.cache = Cache(config.BUFFERS, config.LRU_RIGHT_MAX)
        self.disk = Disk()
        self.processes = []
        for name, accesses in SCENARIO:
            self.processes.append(Process(name, accesses))
        self.run_queue = list(self.processes)
        self.current = None
        self.quantum_left = 0
        self.loading = []

    def log(self, text):
        print("[" + str(self.time).rjust(8) + " us] " + text)

    def all_done(self):
        for p in self.processes:
            if not p.exited:
                return False
        return True

    def op_name(self, op):
        if op == "R":
            return "READ"
        return "WRITE"

    def add_request(self, request):
        self.scheduler.add(request)
        self.log("DRIVER: Buffer " + buffer_name(request.sector) + " scheduled for I/O ("
                 + self.op_name(request.op) + "), queue: " + self.scheduler.show())

    def send_next(self):
        if self.disk.is_busy() or not self.scheduler.has_requests():
            return
        old_track = self.disk.track
        request, reason = self.scheduler.get_next(old_track)
        seek_time, way = self.disk.start(request, self.time)
        self.log("DRIVER: Device strategy " + self.scheduler.name + " chose buffer "
                 + buffer_name(request.sector) + " (" + reason + ")")
        self.log("DRIVER: Move from track " + str(old_track) + " to track " + str(request.track)
                 + " (" + way + "), seek " + str(seek_time) + " us, rotation delay "
                 + str(config.AVG_LATENCY) + " us, sector access " + str(config.SECTOR_TIME) + " us")
        self.log("DRIVER: Next interrupt from disk will be at " + str(self.disk.end_time) + " us")

    def interrupt(self, mode):
        request = self.disk.finish()
        if self.current is None:
            self.log("DRIVER: Interrupt from disk, processor was idle")
        else:
            self.log("DRIVER: Interrupt from disk, process " + self.current.name
                     + " was interrupted in " + mode + " mode")
        self.log("DRIVER: Completed I/O (" + self.op_name(request.op) + ") for buffer "
                 + buffer_name(request.sector))
        if request.op == "R":
            self.loading.remove(request)
            self.cache.add(request.sector)
            self.log("CACHE: Buffer " + buffer_name(request.sector) + " added to cache")
            self.log("CACHE: " + self.cache.show())
        for p in request.waiters:
            p.resumed = True
            self.run_queue.append(p)
            self.log("SCHEDULER: Wake up process " + p.name)
        if request.next_request is not None:
            self.add_request(request.next_request)
        self.time = self.time + config.IRQ_TIME
        if self.current is not None:
            self.quantum_left = self.quantum_left - config.IRQ_TIME
        self.log("... worked for " + str(config.IRQ_TIME) + " us in disk interrupt handler")
        self.send_next()

    def cpu(self, duration, can_stop):
        if can_stop:
            mode = "user"
        else:
            mode = "kernel"
        done = 0
        while done < duration:
            if can_stop and self.quantum_left <= 0:
                break
            rest = duration - done
            if can_stop and rest > self.quantum_left:
                rest = self.quantum_left
            if self.disk.is_busy() and self.disk.end_time <= self.time + rest:
                part = self.disk.end_time - self.time
                self.time = self.time + part
                self.quantum_left = self.quantum_left - part
                done = done + part
                self.interrupt(mode)
            else:
                self.time = self.time + rest
                self.quantum_left = self.quantum_left - rest
                done = done + rest
        return done

    def run_process(self):
        p = self.current
        while True:
            if p.is_done():
                p.exited = True
                self.log("SCHEDULER: Process " + p.name + " exited")
                self.current = None
                return
            if self.quantum_left <= 0:
                self.log("SCHEDULER: Quantum of process " + p.name + " is over, move it to the end of RunQ")
                self.run_queue.append(p)
                self.current = None
                return

            op, sector = p.accesses[p.index]
            if p.step_name() == "user":
                self.user_step(p, op)
            else:
                blocked = self.syscall_step(p, op, sector)
                if blocked:
                    return

    def user_step(self, p, op):
        if p.user_left == 0:
            if op == "R":
                p.user_left = config.READ_PROCESS_TIME
            else:
                p.user_left = config.WRITE_PREPARE_TIME
            self.log("SCHEDULER: User mode for process " + p.name)
        done = self.cpu(p.user_left, True)
        p.user_left = p.user_left - done
        text = "... worked for " + str(done) + " us in user mode"
        if p.user_left == 0:
            text = text + " (completed)"
            p.finish_step()
        self.log(text)

    def block(self, p):
        self.current = None
        self.log("SCHEDULER: Block process " + p.name)

    def syscall_step(self, p, op, sector):
        if p.resumed:
            p.resumed = False
            self.log("SCHEDULER: Process " + p.name + " continues system call, request buffer cache")
        else:
            if op == "R":
                call_name = "read"
                call_time = config.SYSCALL_READ_TIME
            else:
                call_name = "write"
                call_time = config.SYSCALL_WRITE_TIME
            self.log("SCHEDULER: Process " + p.name + " invoked " + call_name + "() for sector " + str(sector))
            self.cpu(call_time, False)
            self.log("... worked for " + str(call_time) + " us in system call, request buffer cache")

        if self.cache.find(sector):
            self.log("CACHE: Buffer " + buffer_name(sector) + " found in cache")
            if p.own_io:
                p.own_io = False
            else:
                self.cache.hit(sector)
            if op == "W":
                self.cache.set_dirty(sector)
                self.log("SCHEDULER: Process " + p.name + " modified buffer " + buffer_name(sector))
            self.log("CACHE: " + self.cache.show())
            p.finish_step()
            return False

        self.log("CACHE: Buffer for sector " + str(sector) + " not found in cache")

        for request in self.loading:
            if request.sector == sector:
                self.log("SCHEDULER: But this buffer is scheduled for I/O (READ)")
                request.waiters.append(p)
                self.block(p)
                return True

        read = Request(None, "R", sector)
        read.waiters.append(p)
        self.loading.append(read)
        p.own_io = True
        self.log("CACHE: Get free buffer")
        victim, was_dirty = self.cache.get_free_buffer()
        if victim is None:
            self.add_request(read)
        else:
            self.log("CACHE: Buffer " + buffer_name(victim) + " removed from cache")
            self.log("CACHE: " + self.cache.show())
            if was_dirty:
                self.log("SCHEDULER: This buffer was modified, will write it")
                write = Request(None, "W", victim)
                write.next_request = read
                self.add_request(write)
            else:
                self.add_request(read)
        self.send_next()
        self.block(p)
        return True

    def wait_for_disk(self):
        self.log("SCHEDULER: Scheduler has nothing to do for " + str(self.disk.end_time - self.time) + " us")
        self.time = self.disk.end_time
        self.interrupt(None)

    def flush_cache(self):
        self.log("SCHEDULER: Flushing buffer cache")
        writes = []
        while True:
            sector, was_dirty = self.cache.remove_last()
            if sector is None:
                break
            self.log("CACHE: Buffer " + buffer_name(sector) + " removed from cache")
            if was_dirty:
                writes.append(Request(None, "W", sector))
        for request in writes:
            self.add_request(request)
        self.send_next()

    def run(self):
        while not self.all_done():
            if self.current is None:
                if len(self.run_queue) > 0:
                    self.current = self.run_queue.pop(0)
                    self.quantum_left = config.QUANTUM
                    self.log("SCHEDULER: Switch context to process " + self.current.name)
                else:
                    self.wait_for_disk()
                    continue
            self.run_process()

        self.log("SCHEDULER: All processes completed")
        self.flush_cache()
        while self.disk.is_busy():
            self.wait_for_disk()
        self.log("SCHEDULER: Scheduler has nothing to do, exit")


def print_info(algorithm):
    print("Buffer cache LRU (right segment max " + str(config.LRU_RIGHT_MAX) + ")")
    print("Device strategy " + algorithm)
    print("")
    for name, accesses in SCENARIO:
        print("Process " + name + ": " + str(accesses))
    print("")
    print("Settings (us): buffers " + str(config.BUFFERS) + ", tracks " + str(config.TRACKS)
          + ", sectors per track " + str(config.SECTORS_PER_TRACK))
    print("    syscall read " + str(config.SYSCALL_READ_TIME) + ", syscall write "
          + str(config.SYSCALL_WRITE_TIME) + ", disk interrupt " + str(config.IRQ_TIME)
          + ", quantum " + str(config.QUANTUM))
    print("    before writing " + str(config.WRITE_PREPARE_TIME) + ", after reading "
          + str(config.READ_PROCESS_TIME) + ", track seek " + str(config.TRACK_MOVE_TIME)
          + ", rewind seek " + str(config.EDGE_MOVE_TIME))
    print("    rotation delay " + str(config.AVG_LATENCY) + ", sector access " + str(config.SECTOR_TIME))
    print("")


def main():
    algorithms = [FIFO, LOOK, FLOOK]
    results = []
    for algorithm in algorithms:
        scheduler = algorithm()
        print("=" * 100)
        print_info(scheduler.name)
        system = System(scheduler)
        system.run()
        print("")
        print(scheduler.name + ": total time " + str(system.time) + " us, total seek time "
              + str(system.disk.total_seek) + " us")
        print("")
        results.append([scheduler.name, system.time, system.disk.total_seek, system.disk.count])

    print("=" * 100)
    print("Comparison of device strategies")
    print("Strategy | Total time, us | Seek time, us | Disk requests")
    for r in results:
        print(r[0] + " | " + str(r[1]) + " | " + str(r[2]) + " | " + str(r[3]))


main()
