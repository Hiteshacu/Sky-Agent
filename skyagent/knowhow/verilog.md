---
name: Digital chip in Verilog
words: verilog, very log, vhdl, fpga, asic, rtl, chip, chips, flip flop, counter, adder, alu, multiplexer, shift register, state machine, traffic light controller, digital circuit, logic circuit, processor, uart, fifo
tools: iverilog, vvp, yosys
---
- design.v: the circuit. Only what hardware can do: no delays, no $display. One clock "clk", one reset "rst"; in always @(posedge clk) use <=, in always @(*) use = and give every output a value in every branch.
- test.v: a module without ports that makes the clock, applies inputs and COMPARES each output with the right value. A wrong value: $display("FAIL ..."), and count it. At the end: if there were none, $display("PASS"), then $finish. Set inputs at the falling edge and look at outputs at the next falling edge.
- In the test, what goes into the circuit is reg, what comes out is wire. NEVER assign to an output of the circuit: the circuit does that. Keep the right value in a variable of your own. The pattern, for a circuit "toggle" with input t and output y:
  module test;
    reg clk = 0, rst = 1, t = 0; wire y; reg want; integer i, bad = 0;
    toggle dut(.clk(clk), .rst(rst), .t(t), .y(y));
    always #5 clk = ~clk;
    initial begin
      repeat (2) @(negedge clk); want = 0;
      if (y !== want) begin bad = bad + 1; $display("FAIL reset: y=%b", y); end
      rst = 0;
      for (i = 0; i < 20; i = i + 1) begin
        t = (i % 3 != 0); @(negedge clk); if (t) want = ~want;
        if (y !== want) begin bad = bad + 1; $display("FAIL %0d: y=%b want=%b", i, y, want); end
      end
      if (bad == 0) $display("PASS"); $finish;
    end
  endmodule
- "want" changes only when the circuit has to change, right after the clock edge and before the comparison, as above. The number of the loop is not the right value. If all values are wrong by one step, "want" is wrong, not the edge: do not try other edges.
- Work out the right values in the test in another way than the circuit does. Test the limits too: overflow, reset in the middle, enable off.
- Then: iverilog -g2012 -Wall -o sim.vvp design.v test.v    and    vvp -n sim.vvp
- If yosys is there, a file synth.ys with these lines, then: yosys -s synth.ys
  read_verilog -sv design.v
  synth
  check -assert
  stat
- A simulation proves the logic, not a finished chip: making one needs a factory's own files.
