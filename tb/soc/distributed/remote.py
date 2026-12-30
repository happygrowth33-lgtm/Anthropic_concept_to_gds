"""Dispatch the second die's records through its firmware and RTL control mesh."""
from packets import Pkt, KIND
import rig
from tables import raw_packet


class Remote:
    def __init__(self, cpu):
        self.cpu = cpu
        self.commands = []
        self.start = cpu.box("done")
        self.packet_count = 0
        cpu.b.hooks[:] = [self.observe]
        # Return a credit only for packets actually accepted from this CPU.
        cpu.d.ack_auto.value = 1

    def observe(self, packet):
        if packet.kind == KIND["REC"]:
            self.commands.append(packet.bits())
        return False

    async def issue(self, word):
        """Send one RAW descriptor. Use the word returned by the mesh."""
        cpu = self.cpu
        packet = Pkt.of(word)
        assert packet.kind == KIND["REC"] and packet.far == 0
        done = self.start + self.packet_count
        assert cpu.box("done") == done and len(self.commands) == self.packet_count
        # Keep a separate address for each record so prefetched lines cannot
        # alias a later descriptor. WIN_SYNC in main.c invalidates old reads.
        addr = rig.LIST + 256*self.packet_count
        cpu.b.hbm.write(cpu.die, 0, addr//64, raw_packet(packet))
        await cpu.command(rig.RAW, rig.WINDOW | addr, cpu.die << 7, 1)
        await cpu.until(lambda: cpu.box("done") == done+1 or cpu.box("n_faults"), 50000, "remote RAW")
        assert cpu.box("n_faults") == 0 and cpu.box("result") == 0, cpu.faults()
        await cpu.until(lambda: len(self.commands) > self.packet_count, 5000, "remote mesh delivery")
        self.packet_count += 1
        assert len(self.commands) == self.packet_count
        received = self.commands[-1]
        assert received == word, ("CPU 1 packet mismatch", self.packet_count, hex(received ^ word))
        return received

    def check(self, count):
        cpu = self.cpu
        assert self.packet_count == len(self.commands) == count > 0
        assert cpu.box("done") == self.start + count and cpu.box("n_faults") == 0
        assert int(cpu.d.mesh_idle.value) and int(cpu.d.in_n.value) == int(cpu.d.in_all.value)
        assert int(cpu.d.mesh_sent.value) == len(cpu.b.out)
        assert int(cpu.d.mesh_received.value) > 0 and cpu.b.reads
        cpu.good()
        cpu.d._log.info(f"REMOTE commands={count} sent={int(cpu.d.mesh_sent.value)} "
                        f"received={int(cpu.d.mesh_received.value)} PASS")
