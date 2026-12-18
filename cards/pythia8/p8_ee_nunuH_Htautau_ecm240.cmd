! e+e- -> Z H, Z -> nu_mu nu_mu~, H -> tautau at 240 GeV, pure Pythia8
! Based on p8_BES_ee_ZH_ecm240.cmd (FCC-config main)
Random:setSeed = on  ! Random:seed is set per job
Main:timesAllowErrors = 5
Init:showChangedSettings = on
Init:showChangedParticleData = off
Next:numberCount = 1000
Next:numberShowLHA = 0
Next:numberShowInfo = 0
Next:numberShowProcess = 0
Next:numberShowEvent = 0

Beams:idA = 11
Beams:idB = -11
Beams:eCM = 240.

! Beam energy spread: 0.165% x 120 GeV
Beams:allowMomentumSpread = on
Beams:sigmaPzA = 0.198
Beams:sigmaPzB = 0.198

! Vertex smearing (mm)
Beams:allowVertexSpread = on
Beams:sigmaVertexX = 9.70e-3
Beams:sigmaVertexY = 25.5E-6
Beams:sigmaVertexZ = 0.64

HiggsSM:ffbar2HZ = on
PartonLevel:ISR = on
PartonLevel:FSR = on

! Long-lived particles: no decay volume, decay everything with c*tau < 100 mm
! (K0S, Lambda, Xi, ... decay; pi+-, K+-, K0L, mu, n stay stable)
ParticleDecays:limitTau0 = on
ParticleDecays:tau0Max = 100.

! Forced decays
23:onMode = off
23:onIfAny = 14
25:m0 = 125.0
25:onMode = off
25:onIfAny = 15
