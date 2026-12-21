// Compiled only by test_setup.py. The interface below never writes Windows settings.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

static class Payload
{
    public const string Version = "2026.12.21.2";
    public const int Prefix = 16;
    public static readonly Entry[] Files = {
        new Entry("PPT_Finder.exe", 3, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        new Entry("README_RO.txt", 3, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
    };
}

sealed class Smoke : IIntegration
{
    public bool Committed { get; private set; }
    Dictionary<string, string> owned = new Dictionary<string, string>();
    bool fail;
    public void Register(Dictionary<string, string> hashes)
    {
        if (fail) throw new IOException("Registration failed");
        owned = hashes;
        Committed = true;
    }
    public string OwnedDigest(string name) { return owned.ContainsKey(name) ? owned[name] : null; }
    public void UndoLinks() { }
    public void RestoreLinks() { }
    public void UnregisterLinks() { }
    public void Forget() { Committed = false; }

    public static void Main()
    {
        if (WindowsIntegration.IsDowngrade("2026.12.21.2", "2.1.0")
            || WindowsIntegration.IsDowngrade("2.1.0.0", "2.1.0")
            || !WindowsIntegration.IsDowngrade("2.1.0.1", "2.1.0")
            || !WindowsIntegration.IsDowngrade("2.1.1", "2.1.0")
            || !WindowsIntegration.IsDowngrade("2026.12.21.3", "2.1.0"))
            throw new Exception("Release downgrade guard failed");
        string payload = Path.GetFullPath("test.bin"), root = Path.GetFullPath("test app");
        var fake = new Smoke();
        var package = new Package(payload, root, fake);
        File.WriteAllText(payload, new string('1', Payload.Prefix) + "abcabc");
        package.Install(n => { });
        if (!fake.Committed || File.ReadAllText(Path.Combine(root, Package.Program)) != "abc")
            throw new Exception("New installation failed");
        string personal = Path.Combine(root, "config.txt"), edited = Path.Combine(root, "README_RO.txt");
        File.WriteAllText(personal, "My music");
        File.WriteAllText(edited, "Personal notes");
        File.WriteAllText(payload, new string('2', Payload.Prefix) + "abcabc");
        fake.fail = true;
        fake.Committed = false;
        try { package.Install(n => { }); throw new Exception("Failed transaction was accepted"); }
        catch (IOException e) { if (e.Message != "Registration failed") throw; }
        if (File.ReadAllText(Path.Combine(root, Package.Remover)) != new string('1', Payload.Prefix))
            throw new Exception("Previous version was not restored");
        fake.fail = false;
        package.Install(n => { });
        if (File.ReadAllText(Path.Combine(root, Package.Remover)) != new string('2', Payload.Prefix))
            throw new Exception("Upgrade failed");
        package.Remove(n => { });
        if (fake.Committed || Directory.GetFileSystemEntries(root).Length != 2 ||
            File.ReadAllText(personal) != "My music" || File.ReadAllText(edited) != "Personal notes")
            throw new Exception("Removal changed user files");
        Console.WriteLine("Passed install, rollback, upgrade, removal and user file preservation");
    }
}
