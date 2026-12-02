# Процес користувача

class Process:
    def __init__(self, name, accesses):
        self.name = name
        self.accesses = accesses
        self.index = 0
        self.step = 0
        self.user_left = 0
        self.exited = False
        self.resumed = False
        self.own_io = False

    def is_done(self):
        return self.index >= len(self.accesses)

    def step_name(self):
        op = self.accesses[self.index][0]
        if op == "R":
            steps = ["syscall", "user"]
        else:
            steps = ["user", "syscall"]
        return steps[self.step]

    def finish_step(self):
        self.step = self.step + 1
        if self.step == 2:
            self.step = 0
            self.index = self.index + 1
