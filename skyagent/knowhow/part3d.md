---
name: 3D part in OpenSCAD
words: openscad, 3d print, 3d printed, 3d model, 3d part, stl, bracket, enclosure, phone stand
tools: openscad
---
- part.scad: every size as a name with its unit at the top (width = 60; // mm). Centre what belongs together. For holes let the cutter stick out 1 mm on both sides.
- A hole exists only where something is taken away. Everything else adds material, also a cylinder in the place of a hole:
  difference() { cube([w, d, h]); for (p = holes) translate([p[0], p[1], -1]) cylinder(h = h + 2, d = hole); }
- The result says what the finished part measures. Compare it with the sizes that were asked for; a part that is too high has cutters that were added.
- Holes for screws need material around them: their centres at least 1.5 times their diameter from the edge.
- Walls at least 2 mm, a gap of 0.3 mm between parts that fit into each other, a flat side down for printing.
- echo("NAME", value) for every size that was asked for, and assert(...) for each condition, so that openscad itself checks it.
- Then: openscad -o part.stl part.scad    The answer must say "Simple: yes" or give no error; warnings are faults too.
- A picture (.png) proves nothing and fails without a screen. Make the .stl first; leave the picture out unless it was asked for.
