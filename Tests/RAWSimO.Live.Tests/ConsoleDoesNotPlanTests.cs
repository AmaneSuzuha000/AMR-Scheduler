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
/// </summary>
public class ConsoleDoesNotPlanTests
{
    // The WPF console is archived. Keep its source guard against the sealed tree.
    private const string SealedCommit = "abb8b2d3f6b3fdf5e47a2c511d132097c37352aa";

    private static string ReadArchive(params string[] args)
    {
        var info = new ProcessStartInfo("git")
        {
            WorkingDirectory = System.AppContext.BaseDirectory,
            RedirectStandardOutput = true,
            UseShellExecute = false,
        };
        foreach (var arg in args)
            info.ArgumentList.Add(arg);
        using var process = Process.Start(info);
        Assert.NotNull(process);
        var output = process!.StandardOutput.ReadToEnd();
        process.WaitForExit();
        Assert.Equal(0, process.ExitCode);
        return output;
    }

    [Fact]
    public void VisualizationSourcesDoNotReferenceTheLocalPlanner()
    {
        var sources = ReadArchive("ls-tree", "--full-tree", "-r", "--name-only", SealedCommit, "RAWSimO.Visualization")
            .Split('\n').Select(p => p.TrimEnd('\r'))
            .Where(p => p.EndsWith(".cs", System.StringComparison.Ordinal)).ToList();
        Assert.NotEmpty(sources);
        var offenders = sources
            .Where(p => Regex.IsMatch(ReadArchive("show", $"{SealedCommit}:{p}"), @"\bAStarPlanner\b|\bMotionParameters\b"))
            .Select(Path.GetFileName)
            .ToList();
        Assert.True(offenders.Count == 0,
            "显示层不得自带规划器，路线必须向 Python 请求。仍在引用本地规划器的文件: " +
            string.Join(", ", offenders));
    }

    [Fact]
    public void VisualizationSourcesAskTheBridgeForRoutes()
    {
        // The positive half of the guard: the console must actually contain the request.
        var text = ReadArchive("show", $"{SealedCommit}:RAWSimO.Visualization/MainWindow.Live.cs");
        Assert.Contains("RouteRequestMessage", text);
        Assert.Contains("ApplyLiveRoute", text);
    }
}
