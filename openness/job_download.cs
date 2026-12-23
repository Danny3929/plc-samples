// Job: compile PLC_Samples and download it to the PLCSIM Advanced instance (PCI interface "PLCSIM"), then start the CPU.
// Every download prompt is answered by a fixed preference list and logged, so nothing is chosen silently.
using System;
using System.IO;
using System.Reflection;
using Siemens.Engineering;
using Siemens.Engineering.HW;
using Siemens.Engineering.HW.Features;
using Siemens.Engineering.SW;
using Siemens.Engineering.Compiler;
using Siemens.Engineering.Download;
using Siemens.Engineering.Download.Configurations;
using Siemens.Engineering.Connection;
using Siemens.Engineering.Online;

public static class Job
{
    static TextWriter L;
    static readonly string[] Prefer = { "StartModule", "StopAll", "ConsistentDownload", "Overwrite", "Reinitialize", "DownloadAll", "Accept", "Trust", "Continue", "Yes" };

    public static void Run(TiaPortal tia, TextWriter log)
    {
        L = log;
        Project project = tia.Projects[0];
        if (project.Name != "PLC_Samples") { log.WriteLine("Refusing: open project is " + project.Name); return; }
        DeviceItem cpu = null; PlcSoftware plc = null;
        foreach (Device d in project.Devices) { FindPlc(d.DeviceItems, ref cpu, ref plc); if (plc != null) break; }

        // The PROFINET port needs a subnet and an address, or the download has nothing to connect to.
        Subnet subnet = null;
        foreach (Subnet s in project.Subnets) if (s.Name == "PN/IE_1") subnet = s;
        if (subnet == null) subnet = project.Subnets.Create("System:Subnet.Ethernet", "PN/IE_1");
        foreach (DeviceItem di in cpu.DeviceItems)
        {
            NetworkInterface ni = di.GetService<NetworkInterface>();
            if (ni == null) continue;
            foreach (Node n in ni.Nodes)
            {
                if (n.ConnectedSubnet == null) { n.ConnectToSubnet(subnet); log.WriteLine("Connected " + di.Name + " to PN/IE_1"); }
                try { log.WriteLine("Node " + n.Name + " address " + n.GetAttribute("Address")); } catch { }
            }
        }

        OnlineProvider op = cpu.GetService<OnlineProvider>();
        if (op != null && op.State == OnlineState.Online) { op.GoOffline(); log.WriteLine("Went offline first."); }

        CompilerResult res = cpu.GetService<ICompilable>().Compile();
        log.WriteLine("Compile HW+SW: " + res.State + " errors " + res.ErrorCount + " warnings " + res.WarningCount);
        foreach (CompilerResultMessage m in res.Messages) Print(m, "  ");
        if (res.ErrorCount > 0) { log.WriteLine("Not downloading: compile errors."); return; }
        project.Save();

        DownloadProvider dp = cpu.GetService<DownloadProvider>();
        ConnectionConfiguration cc = dp.Configuration;
        IConfiguration target = null;
        foreach (ConfigurationMode mode in cc.Modes)
            foreach (ConfigurationPcInterface pc in mode.PcInterfaces)
            {
                log.WriteLine("Mode " + mode.Name + " | PC interface " + pc.Name + " #" + pc.Number);
                foreach (ConfigurationTargetInterface ti in pc.TargetInterfaces)
                {
                    log.WriteLine("    target " + ti.Name);
                    if (target == null && pc.Name.IndexOf("PLCSIM", StringComparison.OrdinalIgnoreCase) >= 0 && mode.Name.IndexOf("PN", StringComparison.OrdinalIgnoreCase) >= 0)
                        target = ti;
                }
            }
        if (target == null) { log.WriteLine("No PLCSIM interface found."); return; }
        log.WriteLine("Using target: " + ((ConfigurationTargetInterface)target).Name);

        DownloadResult r = dp.Download(target, Pre, Post, DownloadOptions.Hardware | DownloadOptions.Software);
        log.WriteLine("Download: " + r.State + " errors " + r.ErrorCount + " warnings " + r.WarningCount);
        foreach (DownloadResultMessage m in r.Messages) PrintD(m, "  ");
    }

    static void Pre(DownloadConfiguration c) { Answer("pre", c); }
    static void Post(DownloadConfiguration c) { Answer("post", c); }

    static void Answer(string when, DownloadConfiguration c)
    {
        Type t = c.GetType();
        string msg = "";
        try { msg = (string)t.GetProperty("Message").GetValue(c, null); } catch { }
        PropertyInfo sel = t.GetProperty("CurrentSelection");
        PropertyInfo chk = t.GetProperty("Checked");
        if (sel != null)
        {
            Array vals = Enum.GetValues(sel.PropertyType);
            object pick = null;
            foreach (string p in Prefer) { foreach (object v in vals) if (v.ToString().IndexOf(p, StringComparison.OrdinalIgnoreCase) >= 0) { pick = v; break; } if (pick != null) break; }
            string all = ""; foreach (object v in vals) all += v + " ";
            if (pick != null) { try { sel.SetValue(c, pick, null); } catch (Exception ex) { L.WriteLine("    set failed: " + ex.Message.Split('\n')[0]); } }
            L.WriteLine("  [" + when + "] " + t.Name + " -> " + pick + "   (options: " + all.Trim() + ") " + msg);
        }
        else if (chk != null)
        {
            try { chk.SetValue(c, true, null); } catch { }
            L.WriteLine("  [" + when + "] " + t.Name + " -> Checked=true " + msg);
        }
        else L.WriteLine("  [" + when + "] " + t.Name + " (info) " + msg);
    }

    static void Print(CompilerResultMessage m, string ind)
    {
        if (m.State != CompilerResultState.Success || m.Messages.Count == 0) L.WriteLine(ind + m.State + ": " + m.Path + " " + m.Description);
        foreach (CompilerResultMessage c in m.Messages) Print(c, ind + "  ");
    }
    static void PrintD(DownloadResultMessage m, string ind)
    {
        L.WriteLine(ind + m.State + ": " + m.Message);
        foreach (DownloadResultMessage c in m.Messages) PrintD(c, ind + "  ");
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
