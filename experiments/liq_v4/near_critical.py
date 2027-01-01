"""LIQ verification V4: expansions that end near the critical pressure, dry or wet by CoolProp's entropy."""

import CoolProp.CoolProp as cp
from rocketforge.application.analysis import fluid_property_provider as g
from rocketforge.engineering.heat_transfer import coolant_fluid
from rocketforge.engineering.power_cycle.expansion import fluid_expansion
for nm,o in (("LH2","ParaHydrogen"),("LCH4","Methane")):
    f=coolant_fluid(nm); tc,pc=cp.PropsSI("Tcrit",o),cp.PropsSI("pcrit",o); bad=ok=0; ex=[]
    for tf in (1.1,1.13,1.16,1.18,1.2,1.22,1.25,1.3):
        for pe in (.95,.98,.99,.995,.999,1.0,1.001,1.005,1.01,1.02,1.05,1.1):
            s=cp.PropsSI("S","T",tf*tc,"P",2*pc,o)
            wet=pe<1 and cp.PropsSI("S","P",pe*pc,"Q",0,o)<s<cp.PropsSI("S","P",pe*pc,"Q",1,o)
            try: fluid_expansion(g.property_provider(),f,inlet_temperature=tf*tc,inlet_pressure=2*pc,exit_pressure=pe*pc,efficiency=1.0); r=None
            except ValueError as e: r=str(e)
            if r and not wet: bad+=1; ex.append((tf,pe,r[:90]))
            if not r and wet: ex.append(("WET ACCEPTED",tf,pe))
            ok+=not r
    print(nm,"accepted",ok,"dry but refused",bad,*ex[:14],sep="\n ")
