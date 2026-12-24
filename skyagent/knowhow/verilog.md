---
name: Digital chip in Verilog
words: verilog, very log, vhdl, fpga, asic, rtl, chip, chips, flip flop, counter, adder, alu, multiplexer, shift register, state machine, traffic light controller, digital circuit, logic circuit, processor, uart, fifo
tools: iverilog, vvp, yosys
---
- design.v: the circuit. Only what hardware can do: no delays, no $display. One clock "clk", one reset "rst"; in always @(posedge clk) use <=, in always @(*) use = and give every output a value in every branch.
- test.v: a module without ports that makes the clock, applies inputs and COMPARES each output with the right value. A wrong value: $display("FAIL ..."), and count it. At the end: if there were none, $display("PASS"), then $finish. Set inputs at the falling edge and look at outputs at the next falling edge.
- Work out the right values in the test in another way than the circuit does. Test the limits too: overflow, reset in the middle, enable off.
- Then: iverilog -g2012 -Wall -o sim.vvp design.v test.v    and    vvp -n sim.vvp
- If yosys is there, a file synth.ys with these lines, then: yosys -s synth.ys
  read_verilog -sv design.v
  synth
  check -assert
  stat
- A simulation proves the logic, not a finished chip: making one needs a factory's own files.
