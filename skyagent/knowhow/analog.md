---
name: Analog circuit in ngspice
words: spice, ngspice, analog circuit, amplifier, low pass, high pass, band pass, filter circuit, oscillator, voltage divider, rectifier, power supply circuit
tools: ngspice
---
- circuit.cir: the first line is only a title. One part a line: R1 in out 1k, C1 out 0 100n, V1 in 0 AC 1. Node 0 is ground. The last line is .end
- Work out the values first (for example f = 1/(2*pi*R*C)) and choose values that can be bought (E12 or E24).
- Between .control and .endc: the analysis (op, tran, ac), then meas for each number that was asked for, then print, then quit. Example: meas ac f3db when vdb(out)=-3
- Then: ngspice -b circuit.cir    Compare each measured number with the wanted one.
