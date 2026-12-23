// Job: NEW project projects_work\PLC_Samples (portfolio samples, 2026-12-23).
// S7-1500 CPU 1511-1 PN (so PLCSIM Advanced can run it), 4 tag tables, SCL FBs Tank_Level + Conveyor_Sort,
// global DBs, LAD FCs Motor_FwdRev + Traffic_Light (SimaticML from gen_lad.py), OB1 Main in SCL. Compiles and saves.
using System;
using System.IO;
using Siemens.Engineering;
using Siemens.Engineering.HW;
using Siemens.Engineering.HW.Features;
using Siemens.Engineering.SW;
using Siemens.Engineering.SW.Blocks;
using Siemens.Engineering.SW.Tags;
using Siemens.Engineering.SW.ExternalSources;
using Siemens.Engineering.Compiler;

public static class Job
{
    // Folder with the SCL sources and LAD XML (the repo's scl\ and ladder\ files copied together). Set PLC_SAMPLES_SRC or edit.
    static readonly string Dir = (Environment.GetEnvironmentVariable("PLC_SAMPLES_SRC") ?? @".\src") .TrimEnd('\\') + @"\";
    static readonly string Work = Environment.GetEnvironmentVariable("PLC_SAMPLES_WORK") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Automation");
    const string Name = "PLC_Samples";

    public static void Run(TiaPortal tia, TextWriter log)
    {
        Project project = null;
        foreach (Project p in tia.Projects) if (p.Name == Name) project = p;
        if (project == null)
        {
            if (tia.Projects.Count > 0) { log.WriteLine("Refusing: another project is open: " + tia.Projects[0].Name); return; }
            string ap = Path.Combine(Work, Name, Name + ".ap19");
            if (File.Exists(ap)) { project = tia.Projects.Open(new FileInfo(ap)); log.WriteLine("Opened " + ap); }
            else { project = tia.Projects.Create(new DirectoryInfo(Work), Name); log.WriteLine("Created " + project.Path.FullName); }
        }

        // Project attributes about simulation (PLCSIM Advanced needs "Support simulation during block compilation").
        foreach (EngineeringAttributeInfo ai in project.GetAttributeInfos())
            if (ai.Name.IndexOf("imulat", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                object v = null; try { v = project.GetAttribute(ai.Name); } catch { }
                log.WriteLine("Project attribute " + ai.Name + " = " + v + " (" + ai.AccessMode + ")");
                try { if (v is bool && !(bool)v) { project.SetAttribute(ai.Name, true); log.WriteLine("  set to True"); } }
                catch (Exception ex) { log.WriteLine("  cannot set: " + First(ex)); }
            }

        Device plcDev = null;
        foreach (Device d in project.Devices) if (d.Name == "PLC_1") plcDev = d;
        if (plcDev == null)
        {
            string[] ids = { "OrderNumber:6ES7 511-1AK02-0AB0/V3.1", "OrderNumber:6ES7 511-1AK02-0AB0/V3.0", "OrderNumber:6ES7 511-1AK02-0AB0/V2.9" };
            foreach (string id in ids)
            {
                try { plcDev = project.Devices.CreateWithItem(id, "PLC_1", "PLC_1"); log.WriteLine("Added PLC_1 = " + id); break; }
                catch (Exception ex) { log.WriteLine("  " + id + " failed: " + First(ex)); }
            }
            if (plcDev == null) { log.WriteLine("No CPU could be added."); return; }
        }
        DeviceItem cpu = null; PlcSoftware plc = null;
        FindPlc(plcDev.DeviceItems, ref cpu, ref plc);
        log.WriteLine("CPU item: " + cpu.Name);

        // Tags: name, type, address, comment, table
        string[,] tags = {
            {"Stop_PB","Bool","%I0.0","Stop push button","Motor_Tags"}, {"Fwd_PB","Bool","%I0.1","Forward push button","Motor_Tags"},
            {"Rev_PB","Bool","%I0.2","Reverse push button","Motor_Tags"}, {"KM1_Fwd","Bool","%Q0.0","Forward contactor KM1","Motor_Tags"},
            {"KM2_Rev","Bool","%Q0.1","Reverse contactor KM2","Motor_Tags"}, {"Run_OK","Bool","%M10.0","Run permit","Motor_Tags"},
            {"Dir_Fwd","Bool","%M10.1","Forward wanted","Motor_Tags"}, {"Dir_Rev","Bool","%M10.2","Reverse wanted","Motor_Tags"},
            {"Changing","Bool","%M10.3","Direction change (dead time)","Motor_Tags"}, {"Dead_Done","Bool","%M10.4","Dead time over","Motor_Tags"},
            {"Start_Edge","Bool","%M10.5","Edge memory for start counter","Motor_Tags"}, {"Motor_Status","Int","%MW12","0 stop 1 fwd 2 rev 3 changing","Motor_Tags"},
            {"Start_Count","Int","%MW14","Starts since power-up","Motor_Tags"},

            {"TL_Enable","Bool","%I1.0","Traffic light on/off switch","Traffic_Tags"}, {"TL_Ped_Button","Bool","%I1.1","Pedestrian button","Traffic_Tags"},
            {"TL_Red","Bool","%Q1.0","Red lamp","Traffic_Tags"}, {"TL_Amber","Bool","%Q1.1","Amber lamp","Traffic_Tags"},
            {"TL_Green","Bool","%Q1.2","Green lamp","Traffic_Tags"}, {"TL_Walk","Bool","%Q1.3","Pedestrian walk lamp","Traffic_Tags"},
            {"TL_Ped_Req","Bool","%M20.0","Pedestrian request latched","Traffic_Tags"}, {"TL_G_Done","Bool","%M20.1","Green time over","Traffic_Tags"},
            {"TL_Gmin_Done","Bool","%M20.2","Short green over","Traffic_Tags"}, {"TL_A_Done","Bool","%M20.3","Amber time over","Traffic_Tags"},
            {"TL_R_Done","Bool","%M20.4","Red time over","Traffic_Tags"}, {"TL_Step","Int","%MW22","0 green 1 amber 2 red","Traffic_Tags"},

            {"Tank_Enable","Bool","%I2.0","Tank auto mode","Tank_Tags"}, {"Tank_Simulate","Bool","%I2.1","Use the tank model","Tank_Tags"},
            {"Tank_Demand","Bool","%I2.2","Plant wants water","Tank_Tags"}, {"Tank_Manual","Bool","%I2.3","Manual pump","Tank_Tags"},
            {"Tank_Ack","Bool","%I2.4","Acknowledge alarm","Tank_Tags"}, {"Tank_Raw","Int","%IW64","Level transmitter raw 0..27648","Tank_Tags"},
            {"Tank_Pump","Bool","%Q2.0","Fill pump","Tank_Tags"}, {"Tank_Outlet","Bool","%Q2.1","Outlet valve","Tank_Tags"},
            {"Tank_Alarm_High","Bool","%M30.0","High level alarm","Tank_Tags"}, {"Tank_Alarm_Low","Bool","%M30.1","Low level alarm","Tank_Tags"},
            {"Tank_Fault","Bool","%M30.2","Level sensor fault","Tank_Tags"}, {"Tank_Status","Int","%MW32","0 off 1 idle 2 filling 3 high 4 fault","Tank_Tags"},
            {"Tank_Level_Pct","Real","%MD34","Level in percent","Tank_Tags"},

            {"Conv_Start","Bool","%I3.0","Start button","Conveyor_Tags"}, {"Conv_Stop","Bool","%I3.1","Stop button","Conveyor_Tags"},
            {"Conv_Reset","Bool","%I3.2","Reset button","Conveyor_Tags"}, {"Conv_Infeed_Eye","Bool","%I3.3","Photo eye at infeed","Conveyor_Tags"},
            {"Conv_Tall_Eye","Bool","%I3.4","Height sensor (tall box)","Conveyor_Tags"}, {"Conv_Divert_Eye","Bool","%I3.5","Photo eye at diverter","Conveyor_Tags"},
            {"Conv_Motor","Bool","%Q3.0","Belt motor","Conveyor_Tags"}, {"Conv_Diverter","Bool","%Q3.1","Diverter cylinder","Conveyor_Tags"},
            {"Conv_Jam","Bool","%M40.0","Jam","Conveyor_Tags"}, {"Conv_Status","Int","%MW42","0 stopped 1 running 2 jam","Conveyor_Tags"},
            {"Conv_Count_Short","Int","%MW44","Short boxes","Conveyor_Tags"}, {"Conv_Count_Tall","Int","%MW46","Tall boxes","Conveyor_Tags"},
            {"Conv_Queue_Len","Int","%MW48","Boxes on the belt","Conveyor_Tags"} };
        for (int r = 0; r < tags.GetLength(0); r++)
        {
            PlcTagTable tt = plc.TagTableGroup.TagTables.Find(tags[r, 4]) ?? plc.TagTableGroup.TagTables.Create(tags[r, 4]);
            PlcTag t = tt.Tags.Find(tags[r, 0]);
            if (t == null) t = tt.Tags.Create(tags[r, 0], tags[r, 1], tags[r, 2]);
            else { t.DataTypeName = tags[r, 1]; t.LogicalAddress = tags[r, 2]; }
            try { t.Comment.Items[0].Text = tags[r, 3]; } catch { }
        }
        log.WriteLine("Tags written: " + tags.GetLength(0));

        // Clean rebuild of the blocks.
        foreach (string b in new[] { "Main", "Motor_FwdRev", "Traffic_Light", "Tank_DB", "Conveyor_DB", "Motor_DB", "Traffic_DB", "Tank_Level", "Conveyor_Sort" })
        { PlcBlock old = plc.BlockGroup.Blocks.Find(b); if (old != null) { old.Delete(); log.WriteLine("Deleted old " + b); } }

        string main = File.ReadAllText(Dir + "Main.scl");
        int ob = main.IndexOf("ORGANIZATION_BLOCK");
        File.WriteAllText(Dir + "build_DBs.db", main.Substring(0, ob));
        File.WriteAllText(Dir + "build_OB1.scl", main.Substring(ob));

        if (!Gen(plc, "Tank_Level", Dir + "Tank_Level.scl", log)) return;
        if (!Gen(plc, "Conveyor_Sort", Dir + "Conveyor_Sort.scl", log)) return;
        if (!Gen(plc, "DBs", Dir + "build_DBs.db", log)) return;
        foreach (string fc in new[] { "FC_Motor_FwdRev.xml", "FC_Traffic_Light.xml" })
        {
            try { plc.BlockGroup.Blocks.Import(new FileInfo(Dir + fc), ImportOptions.Override); log.WriteLine("Imported " + fc); }
            catch (Exception ex) { log.WriteLine("IMPORT FAILED " + fc + ": " + ex.Message); return; }
        }
        if (!Gen(plc, "OB1", Dir + "build_OB1.scl", log)) return;
        foreach (PlcBlock b in plc.BlockGroup.Blocks) log.WriteLine("  Block: " + b.Name + " (" + b.ProgrammingLanguage + ")");

        CompilerResult res = plc.GetService<ICompilable>().Compile();
        log.WriteLine("PLC software compile: " + res.State + "  errors " + res.ErrorCount + "  warnings " + res.WarningCount);
        foreach (CompilerResultMessage m in res.Messages) Print(m, "  ", log);
        CompilerResult hw = cpu.GetService<ICompilable>().Compile();
        log.WriteLine("PLC hardware+software compile: " + hw.State + "  errors " + hw.ErrorCount + "  warnings " + hw.WarningCount);
        foreach (CompilerResultMessage m in hw.Messages) Print(m, "  ", log);
        project.Save();
        log.WriteLine("Saved.");
    }

    static bool Gen(PlcSoftware plc, string name, string file, TextWriter log)
    {
        try
        {
            PlcExternalSource es = plc.ExternalSourceGroup.ExternalSources.Find(name);
            if (es != null) es.Delete();
            es = plc.ExternalSourceGroup.ExternalSources.CreateFromFile(name, file);
            es.GenerateBlocksFromSource(GenerateBlockOption.KeepOnError);
            log.WriteLine("Generated from source " + name);
            return true;
        }
        catch (Exception ex) { log.WriteLine("SOURCE FAILED " + name + ": " + ex.Message); return false; }
    }

    static string First(Exception ex) { return ex.Message.Split('\n')[0]; }

    static void Print(CompilerResultMessage m, string ind, TextWriter log)
    {
        if (m.State != CompilerResultState.Success || m.Messages.Count == 0)
            log.WriteLine(ind + m.State + ": " + m.Path + " " + m.Description);
        foreach (CompilerResultMessage c in m.Messages) Print(c, ind + "  ", log);
    }

    static void FindPlc(DeviceItemComposition items, ref DeviceItem cpu, ref PlcSoftware plc)
    {
        foreach (DeviceItem item in items)
        {
            SoftwareContainer sc = item.GetService<SoftwareContainer>();
            if (sc != null && sc.Software is PlcSoftware) { cpu = item; plc = (PlcSoftware)sc.Software; return; }
            FindPlc(item.DeviceItems, ref cpu, ref plc);
            if (plc != null) return;
        }
    }
}
