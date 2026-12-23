r"""Generate the two LAD functions for the PLC_Samples project as SimaticML (TIA V19).
Run: python -I gen_lad.py  -> FC_Motor_FwdRev.xml, FC_Traffic_Light.xml
Uses ladder_builder.py (Net = one LAD network as SimaticML parts and wires).
"""
import pathlib, sys, xml.dom.minidom
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
from ladder_builder import Net, mltext  # noqa: E402

# Forward/reverse motor (same logic as the lab that passed PLCSIM tests, push buttons on inputs).
MOTOR = [
 ("Run permit (Stop button)", "Stop pressed removes the run permit. Run_OK off = everything resets.",
  [("NC", "Stop_PB")], ("coil", "Run_OK")),
 ("Forward wanted", "FORWARD latches. REVERSE or Stop releases it.",
  [("par", [[("NO", "Fwd_PB")], [("NO", "Dir_Fwd")]]), ("NC", "Rev_PB"), ("NO", "Run_OK")], ("coil", "Dir_Fwd")),
 ("Reverse wanted", "Mirror of network 2.",
  [("par", [[("NO", "Rev_PB")], [("NO", "Dir_Rev")]]), ("NC", "Fwd_PB"), ("NO", "Run_OK")], ("coil", "Dir_Rev")),
 ("Changing direction", "Other direction pressed while running: latch until the 3 s dead time has run out.",
  [("par", [[("NO", "Fwd_PB"), ("NO", "KM2_Rev")], [("NO", "Rev_PB"), ("NO", "KM1_Fwd")], [("NO", "Changing")]]),
   ("NC", "Dead_Done"), ("NO", "Run_OK")], ("coil", "Changing")),
 ("Dead time 3 s", "Both contactors stay off for 3 s so the motor slows down before it is reversed.",
  [("NO", "Changing")], ("ton", "Motor_DB.T_Dead", "T#3s", "Dead_Done")),
 ("KM1 forward contactor", "Software interlock: never with KM2 and never while changing.",
  [("NO", "Dir_Fwd"), ("NC", "Changing"), ("NC", "KM2_Rev"), ("NO", "Run_OK")], ("coil", "KM1_Fwd")),
 ("KM2 reverse contactor", "Mirror of network 6.",
  [("NO", "Dir_Rev"), ("NC", "Changing"), ("NC", "KM1_Fwd"), ("NO", "Run_OK")], ("coil", "KM2_Rev")),
 ("Status: STOPPED = 0", "Status 0 stopped, 1 forward, 2 reverse, 3 changing.",
  [("NC", "KM1_Fwd"), ("NC", "KM2_Rev"), ("NC", "Changing")], ("move", "0", "Int", "Motor_Status")),
 ("Status: FORWARD = 1", "", [("NO", "KM1_Fwd")], ("move", "1", "Int", "Motor_Status")),
 ("Status: REVERSE = 2", "", [("NO", "KM2_Rev")], ("move", "2", "Int", "Motor_Status")),
 ("Status: CHANGING = 3", "", [("NO", "Changing")], ("move", "3", "Int", "Motor_Status")),
 ("Start counter", "+1 each time a contactor pulls in.",
  [("par", [[("NO", "KM1_Fwd")], [("NO", "KM2_Rev")]]), ("ptrig", "Start_Edge")], ("inc", "Int", "Start_Count")),
]

# Traffic light with pedestrian button. Step 0 green, 1 amber, 2 red (walk). One timer per step.
TRAFFIC = [
 ("Pedestrian request", "Button latches a request. It clears when the red (walk) phase starts.",
  [("par", [[("NO", "TL_Ped_Button")], [("NO", "TL_Ped_Req")]]), ("cmp", "Ne", "Int", "TL_Step", "2")], ("coil", "TL_Ped_Req")),
 ("Switched off: hold red", "With the enable switch off the light stays red.",
  [("NC", "TL_Enable")], ("move", "2", "Int", "TL_Step")),
 ("Green time 20 s", "Normal green phase.",
  [("NO", "TL_Enable"), ("cmp", "Eq", "Int", "TL_Step", "0")], ("ton", "Traffic_DB.T_Green", "T#20s", "TL_G_Done")),
 ("Short green 5 s on request", "A waiting pedestrian cuts green to 5 s.",
  [("NO", "TL_Enable"), ("cmp", "Eq", "Int", "TL_Step", "0"), ("NO", "TL_Ped_Req")],
  ("ton", "Traffic_DB.T_Green_Min", "T#5s", "TL_Gmin_Done")),
 ("Green done: go amber", "",
  [("par", [[("NO", "TL_G_Done")], [("NO", "TL_Gmin_Done")]]), ("cmp", "Eq", "Int", "TL_Step", "0")], ("move", "1", "Int", "TL_Step")),
 ("Amber time 3 s", "",
  [("NO", "TL_Enable"), ("cmp", "Eq", "Int", "TL_Step", "1")], ("ton", "Traffic_DB.T_Amber", "T#3s", "TL_A_Done")),
 ("Amber done: go red", "", [("NO", "TL_A_Done"), ("cmp", "Eq", "Int", "TL_Step", "1")], ("move", "2", "Int", "TL_Step")),
 ("Red time 10 s", "Pedestrians cross during red.",
  [("NO", "TL_Enable"), ("cmp", "Eq", "Int", "TL_Step", "2")], ("ton", "Traffic_DB.T_Red", "T#10s", "TL_R_Done")),
 ("Red done: go green", "", [("NO", "TL_R_Done"), ("cmp", "Eq", "Int", "TL_Step", "2")], ("move", "0", "Int", "TL_Step")),
 ("Green lamp", "", [("NO", "TL_Enable"), ("cmp", "Eq", "Int", "TL_Step", "0")], ("coil", "TL_Green")),
 ("Amber lamp", "", [("cmp", "Eq", "Int", "TL_Step", "1")], ("coil", "TL_Amber")),
 ("Red lamp", "", [("cmp", "Eq", "Int", "TL_Step", "2")], ("coil", "TL_Red")),
 ("Walk lamp", "Only while the light is running, never while switched off.",
  [("NO", "TL_Enable"), ("cmp", "Eq", "Int", "TL_Step", "2")], ("coil", "TL_Walk")),
]

IFACE = ('<Interface><Sections xmlns="http://www.siemens.com/automation/Openness/SW/Interface/v5">'
         '<Section Name="Input" /><Section Name="Output" /><Section Name="InOut" /><Section Name="Temp" /><Section Name="Constant" />'
         '<Section Name="Return"><Member Name="Ret_Val" Datatype="Void" Accessibility="Public" /></Section></Sections></Interface>')

def build_fc(name, number, comment, nets):
    units, nid = [], 10
    for title, cmt, series, end in nets:
        n = Net()
        n.end(end, n.series(series, ("rail",)))
        units.append(f'<SW.Blocks.CompileUnit ID="{nid:X}" CompositionName="CompileUnits"><AttributeList>'
                     f'<NetworkSource>{n.xml()}</NetworkSource><ProgrammingLanguage>LAD</ProgrammingLanguage></AttributeList>'
                     f'<ObjectList>{mltext(nid+1, "Comment", cmt)}{mltext(nid+3, "Title", title)}</ObjectList></SW.Blocks.CompileUnit>')
        nid += 8
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Document><Engineering version="V19" />'
            '<SW.Blocks.FC ID="0"><AttributeList>' + IFACE +
            f'<MemoryLayout>Optimized</MemoryLayout><Name>{name}</Name><Namespace /><Number>{number}</Number>'
            '<ProgrammingLanguage>LAD</ProgrammingLanguage></AttributeList>'
            '<ObjectList>' + mltext(1, "Comment", comment) + "".join(units) + mltext(3, "Title", name) +
            '</ObjectList></SW.Blocks.FC></Document>')

if __name__ == "__main__":
    for name, num, cmt, nets in [
        ("Motor_FwdRev", 1, "Forward/reverse motor with interlock and 3 s dead time on reversal.", MOTOR),
        ("Traffic_Light", 2, "Traffic light with pedestrian request: green 20 s (5 s on request), amber 3 s, red/walk 10 s.", TRAFFIC),
    ]:
        out = HERE / f"FC_{name}.xml"
        out.write_text(build_fc(name, num, cmt, nets), encoding="utf-8")
        xml.dom.minidom.parse(str(out))
        print("wrote", out.name, len(nets), "networks")

