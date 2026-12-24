---
name: 3D part in OpenSCAD
words: openscad, 3d print, 3d printed, 3d model, 3d part, stl, bracket, enclosure, phone stand
tools: openscad
---
- part.scad: every size as a name with its unit at the top (width = 60; // mm). Centre what belongs together. For holes let the cutter stick out 1 mm on both sides.
- Walls at least 2 mm, a gap of 0.3 mm between parts that fit into each other, a flat side down for printing.
- echo("NAME", value) for every size that was asked for, and assert(...) for each condition, so that openscad itself checks it.
- Then: openscad -o part.stl part.scad    The answer must say "Simple: yes" or give no error; warnings are faults too.
