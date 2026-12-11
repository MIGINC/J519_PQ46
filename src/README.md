# Patch sources

GNU assembler source (V850, `v850-elf` binutils) of the two parts of `rain-close-fix`. Each `.at_XXXXXXXX` section
is linked at that flash address. `# expect` lines give the stock bytes that the patch replaces. Assembled onto the
stock R 0475 image, the two files give exactly the bytes in [`recipes.json`](../recipes.json).

The comments refer to the investigation notes (`findings/NN`) and bench captures. The blog describes them.
