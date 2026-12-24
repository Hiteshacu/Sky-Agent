---
name: Circuit board in KiCad
words: kicad, pcb, circuit board, printed circuit, schematic, gerber, gerbers
tools: kicad-cli, python
---
- KiCad's files (.kicad_sch, .kicad_pcb, .kicad_pro) are text with brackets. Do not write a long one by hand: write a Python script that writes it, with each part, pad, net and track in a list.
- A board: (kicad_pcb (version 20240108) (generator "sky") (general (thickness 1.6)) (paper "A4") (layers ...) (net 0 "") (net 1 "GND") ... (footprint ...) (segment ...) (gr_rect ... (layer "Edge.Cuts"))). Every pad and track names its net.
- First a table in parts.csv: part, value, package, what it is for. Say in notes.md which voltage and current each part gets, with the sums.
- Checks: kicad-cli pcb drc --exit-code-violations -o drc.txt board.kicad_pcb    and    kicad-cli sch erc --exit-code-violations -o erc.txt board.kicad_sch    then read the report.
- Only when they are clean: kicad-cli pcb export gerbers -o gerbers/ board.kicad_pcb
- A clean check does not prove that the circuit does what it should. Say so. Anything for mains voltage, batteries or the body needs a person who knows it.
