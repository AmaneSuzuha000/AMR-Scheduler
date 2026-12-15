using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Xunit;

namespace RAWSimO.Live.Tests;

/// <summary>
/// The display layer must not contain a second decision core. Route planning lives in
/// Python (amr_sched, and tools/live_bridge/route_service.py for the console's own
/// requests); the console asks over the wire and draws what it gets back.
///
/// This test exists because the console *did* plan locally: MainWindow.Live.cs built a
/// waypoint graph from the loaded instance and ran AStarPlanner on it whenever the operator
/// picked a target. That is exactly the split the architecture forbids, and it is invisible
/// in normal use - the drawn route looked right, so nothing failed. A guard is cheaper than
/// remembering.
///
/// The live RAWSimO.Live production tree is always checked. The archived WPF console guard
/// is additional evidence and only runs when the sealed historical commit is reachable from
/// this clone (squashed public clones do not carry it).
/// </summary>
public class ConsoleDoesNotPlanTests
{
    private const string SealedCommit = "abb8b2d3f6b3fdf5e47a2c511d132097c37352aa";
    private const string LocalPlannerPattern = @"\bAStarPlanner\b|\bMotionParameters\b";

    private static readonly string RepoRoot = FindRepoRoot();

    private static string FindRepoRoot()
    {
        DirectoryInfo? dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "RAWSimO.Live", "RAWSimO.Live.csproj")))
                return dir.FullName;
            dir = dir.Parent;
        }
        throw new DirectoryNotFoundException(
            "RAWSimO.Live/RAWSimO.Live.csproj not found above " + AppContext.BaseDirectory);
    }

    private static string ReadLive(params string[] relativeParts) =>
        File.ReadAllText(Path.Combine(new[] { RepoRoot }.Concat(relativeParts).ToArray()));

    private static IEnumerable<string> LiveSourceFiles()
    {
        var liveRoot = Path.Combine(RepoRoot, "RAWSimO.Live");
        return Directory.EnumerateFiles(liveRoot, "*.cs", SearchOption.AllDirectories)
            .Where(p => !p.Replace('\\', '/').Contains("/bin/", StringComparison.OrdinalIgnoreCase)
                     && !p.Replace('\\', '/').Contains("/obj/", StringComparison.OrdinalIgnoreCase));
    }

    private static bool HasCommit(string sha)
    {
        try
        {
            var info = new ProcessStartInfo("git")
            {
                WorkingDirectory = RepoRoot,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
            };
            info.ArgumentList.Add("cat-file");
            info.ArgumentList.Add("-e");
            info.ArgumentList.Add(sha);
            using var process = Process.Start(info);
            if (process is null)
                return false;
            process.StandardOutput.ReadToEnd();
            process.StandardError.ReadToEnd();
            process.WaitForExit();
            return process.ExitCode == 0;
        }
        catch (Win32Exception)
        {
            return false;
        }
    }

    private static string ReadArchive(params string[] args)
    {
        var info = new ProcessStartInfo("git")
        {
            WorkingDirectory = RepoRoot,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };
        foreach (var arg in args)
            info.ArgumentList.Add(arg);
        using var process = Process.Start(info);
        Assert.NotNull(process);
        var output = process!.StandardOutput.ReadToEnd();
        var error = process.StandardError.ReadToEnd();
        process.WaitForExit();
        Assert.True(process.ExitCode == 0,
            $"git {string.Join(' ', args)} exited {process.ExitCode}: {error}");
        return output;
    }

    [Fact]
    public void VisualizationSourcesDoNotReferenceTheLocalPlanner()
    {
        // Live production tree: nothing outside Planning/ may reference the local planner.
        var offenders = LiveSourceFiles()
            .Where(p => !p.Replace('\\', '/').Contains("/Planning/", StringComparison.OrdinalIgnoreCase))
            .Where(p => Regex.IsMatch(File.ReadAllText(p), LocalPlannerPattern))
            .Select(Path.GetFileName)
            .ToList();
        Assert.True(offenders.Count == 0,
            "显示层不得自带规划器，路线必须向 Python 请求。仍在引用本地规划器的文件: " +
            string.Join(", ", offenders));

        if (!HasCommit(SealedCommit))
            return;

        // Archived WPF console tree: same guard against the sealed historical sources.
        var sources = ReadArchive("ls-tree", "--full-tree", "-r", "--name-only", SealedCommit, "RAWSimO.Visualization")
            .Split('\n').Select(p => p.TrimEnd('\r'))
            .Where(p => p.EndsWith(".cs", StringComparison.Ordinal)).ToList();
        Assert.NotEmpty(sources);
        var archivedOffenders = sources
            .Where(p => Regex.IsMatch(ReadArchive("show", $"{SealedCommit}:{p}"), LocalPlannerPattern))
            .Select(Path.GetFileName)
            .ToList();
        Assert.True(archivedOffenders.Count == 0,
            "显示层不得自带规划器，路线必须向 Python 请求。仍在引用本地规划器的文件: " +
            string.Join(", ", archivedOffenders));
    }

    [Fact]
    public void VisualizationSourcesAskTheBridgeForRoutes()
    {
        // The positive half of the guard against the live production protocol code.
        var liveMessages = ReadLive("RAWSimO.Live", "Protocol", "LiveMessages.cs");
        Assert.Contains("RouteRequestMessage", liveMessages);
        var liveProtocol = ReadLive("RAWSimO.Live", "Protocol", "LiveMessageParser.cs");
        Assert.Contains("route_request", liveProtocol);
        Assert.Contains("RouteRequestMessage", liveProtocol);

        if (!HasCommit(SealedCommit))
            return;

        var text = ReadArchive("show", $"{SealedCommit}:RAWSimO.Visualization/MainWindow.Live.cs");
        Assert.Contains("RouteRequestMessage", text);
        Assert.Contains("ApplyLiveRoute", text);
    }
}
