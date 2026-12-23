r"""Generate OB1 "Main" in LAD as SimaticML (TIA V19) for the forward/reverse motor lab.
Run: python -I gen_ob1.py  -> Main_LAD.xml  (imported by jobs\job50_motor_build.cs)
Spec elements:
  ("NO", tag) / ("NC", tag)           contact; tag = "Name" or "DB.member.sub"
  ("par", [series, series, ...])      parallel branches (OR)
  ("cmp", op, type, tag, value)       compare contact, op in Lt Le Gt Ge Eq Ne
  ("P", tag, edge)                    P contact (rising edge), edge = memory bit tag
  ("ptrig", edge)                     P_TRIG box
  network end: ("coil", tag) | ("move", value, type, tag) | ("ton", "DB.inst", "T#3s"[, q_coil_tag]) | ("inc", type, tag)
"""
import pathlib
from xml.sax.saxutils import escape as esc

NETS = [
 ("Run permit (HMI Stop)", "No physical stop is wired: the HMI Stop button removes the run permit. Run_OK off = everything resets.",
  [("NC", "HMI_Stop")], ("coil", "Run_OK")),
 ("Forward wanted", "FORWARD latches. REVERSE or Stop releases it.",
  [("par", [[("NO", "HMI_Fwd")], [("NO", "Dir_Fwd")]]), ("NC", "HMI_Rev"), ("NO", "Run_OK")], ("coil", "Dir_Fwd")),
 ("Reverse wanted", "Mirror of network 2.",
  [("par", [[("NO", "HMI_Rev")], [("NO", "Dir_Rev")]]), ("NC", "HMI_Fwd"), ("NO", "Run_OK")], ("coil", "Dir_Rev")),
 ("Changing direction", "Other direction pressed while running: latch until the 3 s dead time has run out.",
  [("par", [[("NO", "HMI_Fwd"), ("NO", "KM2_Rev")], [("NO", "HMI_Rev"), ("NO", "KM1_Fwd")], [("NO", "Changing")]]),
   ("NC", "Motor_DB.T_Dead.Q"), ("NO", "Run_OK")], ("coil", "Changing")),
 ("Dead time 3 s", "Both contactors stay off for 3 s so the motor slows down before it is reversed.",
  [("NO", "Changing")], ("ton", "Motor_DB.T_Dead", "T#3s")),
 ("KM1 forward contactor", "Software interlock: never with KM2 and never while changing. Hardwired NC aux contacts back this up.",
  [("NO", "Dir_Fwd"), ("NC", "Changing"), ("NC", "KM2_Rev"), ("NO", "Run_OK")], ("coil", "KM1_Fwd")),
 ("KM2 reverse contactor", "Mirror of network 6.",
  [("NO", "Dir_Rev"), ("NC", "Changing"), ("NC", "KM1_Fwd"), ("NO", "Run_OK")], ("coil", "KM2_Rev")),
 ("HMI status: STOPPED = 0", "Status 0 stopped, 1 forward, 2 reverse, 3 changing.",
  [("NC", "KM1_Fwd"), ("NC", "KM2_Rev"), ("NC", "Changing")], ("move", "0", "Int", "Status")),
 ("HMI status: FORWARD = 1", "", [("NO", "KM1_Fwd")], ("move", "1", "Int", "Status")),
 ("HMI status: REVERSE = 2", "", [("NO", "KM2_Rev")], ("move", "2", "Int", "Status")),
 ("HMI status: CHANGING = 3", "", [("NO", "Changing")], ("move", "3", "Int", "Status")),
 ("Countdown 3", "First second of the dead time.",
  [("NO", "Changing"), ("cmp", "Lt", "Time", "Motor_DB.T_Dead.ET", "T#1s")], ("move", "3", "Int", "Countdown_s")),
 ("Countdown 2", "",
  [("NO", "Changing"), ("cmp", "Ge", "Time", "Motor_DB.T_Dead.ET", "T#1s"), ("cmp", "Lt", "Time", "Motor_DB.T_Dead.ET", "T#2s")],
  ("move", "2", "Int", "Countdown_s")),
 ("Countdown 1", "",
  [("NO", "Changing"), ("cmp", "Ge", "Time", "Motor_DB.T_Dead.ET", "T#2s")], ("move", "1", "Int", "Countdown_s")),
 ("Countdown 0 when idle", "", [("NC", "Changing")], ("move", "0", "Int", "Countdown_s")),
 ("Start counter", "+1 each time a contactor pulls in.",
  [("par", [[("NO", "KM1_Fwd")], [("NO", "KM2_Rev")]]), ("ptrig", "Start_Edge")], ("inc", "Int", "Start_Count")),
 ("1 s pulse", "Self-resetting timer. Q goes to Sec_Pulse (TRUE for one scan every second while a contactor is on). "
  "Not T_Sec.Q directly: on S7-1200 reading T_Sec.Q updates the timer, so the counter never saw the pulse (found in PLCSIM).",
  [("par", [[("NO", "KM1_Fwd")], [("NO", "KM2_Rev")]]), ("NC", "Sec_Pulse")], ("ton", "Motor_DB.T_Sec", "T#1s", "Sec_Pulse")),
 ("Run time in seconds", "+1 on every 1 s pulse.",
  [("NO", "Sec_Pulse")], ("inc", "DInt", "Run_Time_s")),
]

class Net:
    def __init__(self):
        self.uid = 20
        self.parts, self.conns = [], []   # conns: (src, dst); src/dst = ("rail",) | ("pin", uid, name) | ("ident", uid)
    def new(self):
        self.uid += 1
        return self.uid
    def access(self, tag):
        u = self.new()
        comps = "".join(f'<Component Name="{esc(c)}" />' for c in tag.split("."))
        self.parts.append(f'<Access Scope="GlobalVariable" UId="{u}"><Symbol>{comps}</Symbol></Access>')
        return u
    def const(self, value, ctype):
        u = self.new()
        if ctype == "Time":
            self.parts.append(f'<Access Scope="TypedConstant" UId="{u}"><Constant><ConstantValue>{esc(value)}</ConstantValue></Constant></Access>')
        else:
            self.parts.append(f'<Access Scope="LiteralConstant" UId="{u}"><Constant><ConstantType>{ctype}</ConstantType>'
                              f'<ConstantValue>{esc(value)}</ConstantValue></Constant></Access>')
        return u
    def part(self, xml_fn):
        u = self.new()
        self.parts.append(xml_fn(u))
        return u
    def wire(self, src, dst):
        self.conns.append((src, dst))

    def series(self, elems, src):
        for e in elems:
            src = self.element(e, src)
        return src

    def element(self, e, src):
        k = e[0]
        if k in ("NO", "NC"):
            a = self.access(e[1])
            neg = '<Negated Name="operand" />' if k == "NC" else ""
            c = self.part(lambda u: f'<Part Name="Contact" UId="{u}">{neg}</Part>')
            self.wire(src, ("pin", c, "in")); self.wire(("ident", a), ("pin", c, "operand"))
            return ("pin", c, "out")
        if k == "par":
            ends = [self.series(b, src) for b in e[1]]
            n = len(ends)
            o = self.part(lambda u: f'<Part Name="O" UId="{u}"><TemplateValue Name="Card" Type="Cardinality">{n}</TemplateValue></Part>')
            for i, end in enumerate(ends, 1):
                self.wire(end, ("pin", o, f"in{i}"))
            return ("pin", o, "out")
        if k == "cmp":
            _, op, typ, tag, val = e
            a = self.access(tag); v = self.const(val, typ)
            c = self.part(lambda u: f'<Part Name="{op}" UId="{u}"><TemplateValue Name="SrcType" Type="Type">{typ}</TemplateValue></Part>')
            self.wire(src, ("pin", c, "pre")); self.wire(("ident", a), ("pin", c, "in1")); self.wire(("ident", v), ("pin", c, "in2"))
            return ("pin", c, "out")
        if k == "P":
            a = self.access(e[1]); b = self.access(e[2])
            c = self.part(lambda u: f'<Part Name="PContact" UId="{u}" />')
            self.wire(src, ("pin", c, "in")); self.wire(("ident", a), ("pin", c, "operand")); self.wire(("ident", b), ("pin", c, "bit"))
            return ("pin", c, "out")
        if k == "ptrig":
            b = self.access(e[1])
            c = self.part(lambda u: f'<Part Name="PBox" UId="{u}" />')
            self.wire(src, ("pin", c, "in")); self.wire(("ident", b), ("pin", c, "bit"))
            return ("pin", c, "out")
        raise ValueError(k)

    def end(self, e, src):
        k = e[0]
        if k == "coil":
            a = self.access(e[1])
            c = self.part(lambda u: f'<Part Name="Coil" UId="{u}" />')
            self.wire(src, ("pin", c, "in")); self.wire(("ident", a), ("pin", c, "operand"))
        elif k == "move":
            _, val, typ, tag = e
            v = self.const(val, typ); a = self.access(tag)
            c = self.part(lambda u: f'<Part Name="Move" UId="{u}" DisabledENO="false"><TemplateValue Name="Card" Type="Cardinality">1</TemplateValue></Part>')
            self.wire(src, ("pin", c, "en")); self.wire(("ident", v), ("pin", c, "in")); self.wire(("pin", c, "out1"), ("ident", a))
        elif k == "ton":
            _, inst, pt, *qtag = e
            comps = "".join(f'<Component Name="{esc(x)}" />' for x in inst.split("."))
            v = self.const(pt, "Time")
            def ton(u):
                iu = u + 1000
                return (f'<Part Name="TON" Version="1.0" UId="{u}"><Instance Scope="GlobalVariable" UId="{iu}">{comps}</Instance>'
                        f'<TemplateValue Name="time_type" Type="Type">Time</TemplateValue></Part>')
            c = self.part(ton)
            self.wire(src, ("pin", c, "IN")); self.wire(("ident", v), ("pin", c, "PT"))
            if qtag:
                coil = self.part(lambda u: f'<Part Name="Coil" UId="{u}" />'); qa = self.access(qtag[0])
                self.wire(("pin", c, "Q"), ("pin", coil, "in")); self.wire(("ident", qa), ("pin", coil, "operand"))
            else:
                self.wire(("pin", c, "Q"), ("open",))
            self.wire(("pin", c, "ET"), ("open",))
        elif k == "inc":
            _, typ, tag = e
            a = self.access(tag); one = self.const("1", typ); a2 = self.access(tag)
            c = self.part(lambda u: f'<Part Name="Add" UId="{u}"><TemplateValue Name="Card" Type="Cardinality">2</TemplateValue>'
                                    f'<TemplateValue Name="SrcType" Type="Type">{typ}</TemplateValue></Part>')
            self.wire(src, ("pin", c, "en")); self.wire(("ident", a), ("pin", c, "in1")); self.wire(("ident", one), ("pin", c, "in2"))
            self.wire(("pin", c, "out"), ("ident", a2))
        else:
            raise ValueError(k)

    def xml(self):
        # group connections by source; each source becomes one Wire
        order, groups = [], {}
        for s, d in self.conns:
            if s not in groups:
                groups[s] = []; order.append(s)
            groups[s].append(d)
        def con(x):
            if x[0] == "rail": return "<Powerrail />"
            if x[0] == "pin": return f'<NameCon UId="{x[1]}" Name="{x[2]}" />'
            if x[0] == "ident": return f'<IdentCon UId="{x[1]}" />'
            if x[0] == "open": return f'<OpenCon UId="{self.new()}" />'
        wires = []
        for s in order:
            w = self.new()
            wires.append(f'<Wire UId="{w}">{con(s)}{"".join(con(d) for d in groups[s])}</Wire>')
        return ('<FlgNet xmlns="http://www.siemens.com/automation/Openness/SW/NetworkSource/FlgNet/v5">'
                f'<Parts>{"".join(self.parts)}</Parts><Wires>{"".join(wires)}</Wires></FlgNet>')

def mltext(id_, comp, text):
    return (f'<MultilingualText ID="{id_:X}" CompositionName="{comp}"><ObjectList>'
            f'<MultilingualTextItem ID="{id_+1:X}" CompositionName="Items"><AttributeList><Culture>en-US</Culture>'
            f'<Text>{esc(text)}</Text></AttributeList></MultilingualTextItem></ObjectList></MultilingualText>')

def build():
    units, nid = [], 10
    for title, comment, series, end in NETS:
        n = Net()
        n.end(end, n.series(series, ("rail",)))
        units.append(f'<SW.Blocks.CompileUnit ID="{nid:X}" CompositionName="CompileUnits"><AttributeList>'
                     f'<NetworkSource>{n.xml()}</NetworkSource><ProgrammingLanguage>LAD</ProgrammingLanguage></AttributeList>'
                     f'<ObjectList>{mltext(nid+1, "Comment", comment)}{mltext(nid+3, "Title", title)}</ObjectList></SW.Blocks.CompileUnit>')
        nid += 8
    iface = ('<Interface><Sections xmlns="http://www.siemens.com/automation/Openness/SW/Interface/v5">'
             '<Section Name="Input"><Member Name="Initial_Call" Datatype="Bool" Accessibility="Public" Informative="true" />'
             '<Member Name="Remanence" Datatype="Bool" Accessibility="Public" Informative="true" /></Section>'
             '<Section Name="Temp" /><Section Name="Constant" /></Sections></Interface>')
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Document><Engineering version="V19" />'
            '<SW.Blocks.OB ID="0"><AttributeList>' + iface +
            '<MemoryLayout>Optimized</MemoryLayout><Name>Main</Name><Namespace /><Number>1</Number>'
            '<ProgrammingLanguage>LAD</ProgrammingLanguage><SecondaryType>ProgramCycle</SecondaryType></AttributeList>'
            '<ObjectList>' + mltext(1, "Comment", "Forward/reverse motor, lab 1. HMI-only control, 3 s dead time on reversal.") +
            "".join(units) + mltext(3, "Title", "Main program") + '</ObjectList></SW.Blocks.OB></Document>')

if __name__ == "__main__":
    out = pathlib.Path(__file__).parent / "Main_LAD.xml"
    out.write_text(build(), encoding="utf-8")
    import xml.dom.minidom; xml.dom.minidom.parse(str(out))
    print("wrote", out, len(NETS), "networks")
