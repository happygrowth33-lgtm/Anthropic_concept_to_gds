"""Digital pin-contract checks for hbf_die_chain, without a physical TSV model."""
from collections import deque
from random import Random
import cocotb
from cocotb.triggers import Timer

STAGES = 4
W = 1152
MASK = (1 << W) - 1
GROUP = ('l_nc_op','l_nc_plane','l_nc_row','l_nc_lvl')
WIDTH = (3,7,17,3)


def bit(x,i):
    return (x >> i) & 1


def lane(x,i,w):
    return (x >> (i*w)) & ((1 << w)-1)


def drive(dut, name, pair, width):
    getattr(dut,name).value = pair[0] | (pair[1] << width)


def read(dut,name):
    return int(getattr(dut,name).value)


async def exercise(dut, scenario):
    rng = Random(17)
    assert len(dut.nq_data) == 2*W and len(dut.np_idle)==128
    inputs = ('l_nc_valid',*GROUP,'nc_ready','nr_ready','np_data','np_idle','np_fail',
              'l_nd_valid','l_nd_plane','l_nd_beat','l_nd_free','l_ni_valid',
              'l_ni_plane','l_ni_beat','l_ni_data','nq_valid','nq_data')
    dut.clk.value=0
    dut.rst_n.value=0
    for key in inputs:
        getattr(dut,key).value=0
    delay=Timer(1,unit='ns')
    q=[deque(),deque()]
    pin=[deque(),deque()]
    due=[None,None]
    stalled=[None,None]
    received=[0,0]
    held=[0,0]
    warm=[0,0]
    moving = scenario=='walking'
    total=2*W if moving else 1200
    for cycle in range(-8,total+24):
        reset=0 if cycle < -6 else 2 if scenario=='reset' and 498<=cycle<504 else 3
        dut.rst_n.value=reset
        live = 0 <= cycle < total
        for i in (0,1):
            warm[i]=warm[i]+1 if bit(reset,i) else 0
            if not bit(reset,i):
                q[i].clear()
                due[i]=stalled[i]=None
                pin[i].clear()
            if live and warm[i]>STAGES and due[i] is None:
                due[i]=tuple(rng.getrandbits(w) for w in WIDTH)
        valid=sum(1<<i for i in (0,1) if due[i] is not None)
        dut.l_nc_valid.value=valid
        for k,(name,w) in enumerate(zip(GROUP,WIDTH)):
            drive(dut,name,[x[k] if x else 0 for x in due],w)
        ready=(rng.getrandbits(2) if live and not moving else 3)
        dut.nc_ready.value=ready
        for name in ('np_data','np_idle','np_fail'):
            getattr(dut,name).value=rng.getrandbits(128)
        dut.nr_ready.value=rng.getrandbits(2)
        for name in ('l_nd_valid','l_ni_valid','nq_valid'):
            getattr(dut,name).value=(3 if moving else rng.getrandbits(2)) & valid
        for name,w in [('l_nd_plane',7),('l_nd_beat',5),('l_nd_free',1),('l_ni_plane',7),('l_ni_beat',5)]:
            getattr(dut,name).value=rng.getrandbits(2*w)
        for name,offset in [('nq_data',137),('l_ni_data',0)]:
            patterns=[(1 << ((cycle+offset+i*79)%W)) ^ (MASK if cycle>=W else 0) for i in (0,1)]
            drive(dut,name,patterns if moving else [rng.getrandbits(W),rng.getrandbits(W)],W)
        await delay
        for i in (0,1):
            if not bit(reset,i):
                for x in ('nc_valid','l_nq_valid','nd_valid','ni_valid','l_nr_ready'):
                    assert not bit(read(dut,x),i), (cycle,x,i)
                assert not (read(dut,'l_np_idle') & ((int('55'*16,16))<<i))
                continue
            if bit(read(dut,'nc_valid'),i):
                out=tuple(lane(read(dut,name[2:]),i,w) for name,w in zip(GROUP,WIDTH))
                assert q[i] and q[i][0]==out,(cycle,'command',i)
                assert stalled[i] in (None,out)
                if bit(ready,i):
                    q[i].popleft()
                    received[i]+=1
                    stalled[i]=None
                else:
                    stalled[i]=out
                    held[i]+=1
            else:
                assert stalled[i] is None
            if due[i] and bit(read(dut,'l_nc_ready'),i):
                q[i].append(due[i])
                due[i]=None
            pin[i].append({x:read(dut,x) for x in inputs})
        dut.clk.value=3
        await delay
        dut.clk.value=0
        await delay
        for i in (0,1):
            if len(pin[i]) < STAGES:
                continue
            past=pin[i].popleft()
            if warm[i] < 2*STAGES:
                continue
            for name in ('np_data','np_idle','np_fail'):
                assert ((read(dut,'l_'+name)^past[name]) & (int('55'*16,16)<<i))==0,(cycle,name,i)
            assert bit(read(dut,'l_nr_ready'),i)==bit(past['nr_ready'],i)
            for bus,fields in [('nd',{'plane':7,'beat':5,'free':1}),
                               ('ni',{'data':W,'plane':7,'beat':5}),('nq',{'data':W})]:
                a,b=('','l_') if bus=='nq' else ('l_','')
                key=bus+'_valid'
                assert bit(read(dut,b+key),i)==bit(past[a+key],i),(cycle,key,i)
                if bit(past[a+key],i):
                    for field,w in fields.items():
                        key=bus+'_'+field
                        assert lane(read(dut,b+key),i,w)==lane(past[a+key],i,w),(cycle,key,i)
    assert all(not x for x in q) and min(received)>400
    assert moving or min(held)>250
    dut._log.info("checked %s, commands received %s, stalled cycles %s",scenario,received,held)


@cocotb.test()
async def walking(dut):
    """Both polarities of every data bit in each direction, with distinct lane phases."""
    await exercise(dut,'walking')


@cocotb.test()
async def stalls(dut):
    """Independent ready stalls, scoreboard of commands, beat tags and plane status."""
    await exercise(dut,'stalls')


@cocotb.test()
async def reset(dut):
    """Reset core-side path 0 in flight while checking every transfer on path 1."""
    await exercise(dut,'reset')


if __name__=='__main__':
    import sys
    from pathlib import Path
    from cocotb_tools.runner import get_runner
    root=Path(sys.argv[1]).resolve()
    build=root/'build/vertical'
    runner=get_runner('verilator')
    files=['hbf_fifo','hbf_die_pins','hbf_die_chain']
    runner.build(sources=[root/'rtl/hbf'/(f+'.sv') for f in files],hdl_toplevel='hbf_die_chain',
                 build_dir=build,build_args=['--assert','-Wno-fatal'],always=True)
    runner.test(hdl_toplevel='hbf_die_chain',test_module='vertical',seed=1,build_dir=build)
