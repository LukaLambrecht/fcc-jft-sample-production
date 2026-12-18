! Whizard LHE (nu_mu nu_mu~ H, with ISR and beam energy spread) + Pythia8, H -> tautau
Random:setSeed = on  ! Random:seed is set per job
Main:timesAllowErrors = 5
Init:showChangedSettings = on
Init:showChangedParticleData = off
Next:numberCount = 1000
Next:numberShowLHA = 0
Next:numberShowInfo = 0
Next:numberShowProcess = 0
Next:numberShowEvent = 0

! Beams:LHEF is set per job. Beam spread and ISR are already in the LHE file.
Beams:frameType = 4
Beams:setProductionScalesFromLHEF = off
PartonLevel:ISR = off
PartonLevel:FSR = on
! Keep the LHE kinematics: do not let Pythia add beam remnants
PDF:lepton = off
PartonLevel:Remnants = off
Check:epTolErr = 1e-1
LesHouches:matchInOut = off

! Vertex smearing (mm)
Beams:allowVertexSpread = on
Beams:sigmaVertexX = 9.70e-3
Beams:sigmaVertexY = 25.5E-6
Beams:sigmaVertexZ = 0.64

! Long-lived particles: no decay volume, decay everything with c*tau < 100 mm
! (K0S, Lambda, Xi, ... decay; pi+-, K+-, K0L, mu, n stay stable)
ParticleDecays:limitTau0 = on
ParticleDecays:tau0Max = 100.

! Forced decay
25:m0 = 125.0
25:onMode = off
25:onIfAny = 15
