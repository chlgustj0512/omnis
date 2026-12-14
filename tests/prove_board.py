"""Verify the actual file produced by the release compiler with two external tools."""
from check_board import (
    ROOT, OUT, RELEASE, CLOCK, COMB, Path, read, digest, driver, prepare, observe, stimulus,
    sha256, sys, tempfile
)
from test_clock import iv
from test_circuits import yosys

STEP = """module compare(input clk, rst, a, b, output same);
wire [2:0] left,right;
wire locked;
omnis actual(clk,rst,a,b,left,right,locked);
reg [2:0] x,y;
reg held;
always @(posedge clk)
  if(rst) begin x <= 0; y <= 0; held <= 0; end
  else begin
    if(a && !b && !held && x != 7) x <= x + 1'b1;
    if(b && !a && !held && y != 7) y <= y + 1'b1;
    held <= a || b;
  end
assign same = (x==left) && (y==right) && (held==locked);
endmodule
"""
COMBINATIONAL = """module compare(input [2:0] score, input blocked, mine, other, output same);
wire [2:0] result;
omnis actual(score,blocked,mine,other,result);
assign same = result == ((mine && !other && !blocked && score<7) ? score+1'b1 : score);
endmodule
"""
SIM = """module tb;
reg clk=0, rst, a, b;
wire [2:0] left,right;
wire locked;
omnis dut(clk,rst,a,b,left,right,locked);
integer i;
reg [2:0] inputs [0:LAST];
initial begin
    $readmemb("pulses.mem", inputs);
    for(i=0;i<=LAST;i=i+1) begin
        {rst,a,b}=inputs[i];
        #1 clk=1;
        #1 $display("%b%b%b",left,right,locked);
        #1 clk=0;
    end
end
endmodule
"""


def formal(folder, source, spec, seq):
    (folder/"test.v").write_bytes(source.read_bytes())
    script = "read_verilog test.v ref.v; prep -top compare -flatten; check -assert; sat -verify "
    if seq:
        script += "-seq 2 -set-at 1 same 1 -prove-skip 1 "
    script += "-prove same 1 -timeout 20"
    for negative in (False,True):
        reference = spec
        if negative:
            reference = spec.replace("!held && x", "1'b1 && x") if seq else spec.replace("!blocked", "blocked")
            assert reference != spec
        (folder/"ref.v").write_text(reference,"ascii")
        out = yosys(folder,"-Q","-p",script)
        if negative:
            assert out.returncode and "proof did fail" in out.stderr, out.stderr[-500:]
        else:
            assert not out.returncode and "no model found: SUCCESS" in out.stdout,(out.stderr[-500:],out.stdout[-300:])
    return dict(file=digest(source), reference=sha256(spec.encode()).hexdigest(), script=script, passed=True, negative=True)


def proof(folder):
    prepare(folder, RELEASE)
    measured, trace = observe(folder)
    saved = read(OUT/"distribution.json")
    assert all(saved[key] == value for key,value in measured.items())
    assert saved["files"][CLOCK] == digest(folder/CLOCK)
    points = list(stimulus())[1:]
    stream = "".join(f"{r}{a}{b}\n" for r,a,b,_ in points)
    (folder/"pulses.mem").write_text(stream, "ascii", newline="\n")
    # test_clock.iv starts vvp in ROOT, not in the Verilog source directory.
    memory = (folder / "pulses.mem").relative_to(ROOT).as_posix()
    tb = SIM.replace("LAST",str(len(points)-1)).replace("pulses.mem",memory)
    (folder/"tb.v").write_text(tb, "ascii")
    (folder/"game.v").write_bytes((folder/CLOCK).read_bytes())
    iv(folder,"iverilog",["-B","-g2005","-s","tb","-o","board.vvp","game.v","tb.v"])
    output = iv(folder,"vvp",["-M","board.vvp"])
    received = output.splitlines()
    if received != trace:
        idx = next((i for i,(x,y) in enumerate(zip(received,trace)) if x != y),min(len(received),len(trace)))
        raise AssertionError((len(received), len(trace), idx, received[max(idx-2,0):idx+4],trace[max(idx-2,0):idx+4],points[max(idx-2,0):idx+4]))
    return dict(compiler=digest(RELEASE), pulses=len(trace), waveform=sha256(output.encode()).hexdigest(),
                combinational=formal(folder,folder/COMB,COMBINATIONAL,False),
                sequential=formal(folder,folder/CLOCK,STEP,True),
                icarus=iv(folder,"iverilog",["-V"]).splitlines()[0],yosys=yosys(folder,"-V").stdout.strip())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data = proof(Path(d))
    if "--record" in sys.argv:
        driver.sealed(OUT/"external.json",data)
    assert data == read(OUT/"external.json")
    print("PASS",data["pulses"],"clock edges, two proofs and two negative controls")
