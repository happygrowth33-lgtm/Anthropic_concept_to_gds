"""Questions of two outside reviews about the resets, answered with the real registers of the channels: review_rst.sv, which checks itself."""
import cocotb
from cocotb.triggers import Timer


async def whole(dut, half):
    dut.go.value = 0
    dut.half.value = half
    await Timer(10, "ns")
    dut.go.value = 1
    for _ in range(2000):
        await Timer(5, "us")
        if int(dut.done.value):
            break
    else:
        raise AssertionError("the bench does not come to its end")
    n, bad = int(dut.cases.value), int(dut.wrong.value)
    dut._log.info(f"reference clock of {500_000 // half} MHz: {n} questions, {bad} answered wrongly")
    assert n == 44 and bad == 0, f"{bad} of {n} answers are wrong, see the lines marked WRONG"


@cocotb.test()
async def test_review_200mhz(dut):
    await whole(dut, 2500)


@cocotb.test()
async def test_review_100mhz(dut):
    await whole(dut, 5000)
