# KitNET
Source: https://github.com/ymirsky/KitNET-py
Pinned upstream commit: 02eb5e804568ee9f3968d4fc5bdfd37a9c0bc190
MIT, original copyright notices retained. Four upstream Python files and license.
Local changes: relative imports, initialize ensemble before optional feature map,
use numpy.inf for NumPy 2, remove global numpy error configuration, clip sigmoid
input to avoid overflow. No additional weights or example packet captures.
Only imported by offline qualification, not the web process.
Reference: Kitsune: An Ensemble of Autoencoders for Online Network Intrusion Detection (NDSS 2018).
