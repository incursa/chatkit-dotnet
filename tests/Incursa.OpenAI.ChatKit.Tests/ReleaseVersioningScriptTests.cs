using System.Diagnostics;

namespace Incursa.OpenAI.ChatKit.Tests;

/// <summary>Regression tests for the release versioning script.</summary>
public sealed class ReleaseVersioningScriptTests
{
    /// <summary>The release versioning script can advance from a tagged commit when the working tree is dirty.</summary>
    /// <intent>Protect release versioning for local release preparation on top of an already-tagged HEAD commit.</intent>
    /// <scenario>REPO-RELEASE-001</scenario>
    /// <behavior>When HEAD already has a release tag and tracked changes exist, the script continues instead of failing on the existing HEAD tag guard.</behavior>
    [Fact]
    public async Task InvokeReleaseVersioning_AllowsDirtyTreeOnTaggedHead_WhenTagCreationIsSkipped()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);

        string output = await InvokePowerShellAsync(
            temp.Path,
            """
            & ./scripts/release/Invoke-ReleaseVersioning.ps1 -Version 1.0.15 -NoCommit -NoTag -NoPush
            """);

        Assert.Contains("Prior release tag: v1.0.14", output, StringComparison.Ordinal);
        Assert.Contains("Prepared local version 1.0.15", output, StringComparison.Ordinal);
        Assert.Contains("<Version>1.0.15</Version>", await File.ReadAllTextAsync(Path.Combine(temp.Path, "Directory.Build.props")), StringComparison.Ordinal);
        await RunProcessAsync(temp.Path, "git", "diff --cached --exit-code");
        await RunProcessAsync(temp.Path, "git", "diff --exit-code v1.0.14 HEAD");
    }

    /// <summary>Local version preparation and package qualification enforce the same version floor.</summary>
    /// <intent>Prevent a manual bump from overlooking a removed public declaration.</intent>
    /// <scenario>REPO-RELEASE-002</scenario>
    /// <behavior>Both scripts reject a minor bump after a breaking change, leaving local properties untouched.</behavior>
    [Fact]
    public async Task InvokeReleaseVersioning_RejectsExplicitMinorBump_WhenApiDiffIsBreaking()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);

        await File.WriteAllTextAsync(
            Path.Combine(temp.Path, "src", "Test.Library", "PublicAPI.Shipped.txt"),
            """
            #nullable enable
            namespace Test.Library
            {
                public sealed class Example
                {
                    public void DoWork() { }
                }
            }
            """);

        await AssertRejectedAsync(temp.Path, "Invoke-ReleaseVersioning.ps1 -Bump Minor -NoCommit -NoTag -NoPush", "2.0.0");
        await AssertRejectedAsync(temp.Path, "validate-public-api-versioning.ps1 -Tag v1.1.0 -Bump Minor", "2.0.0");
        Assert.Contains("<Version>1.0.14</Version>", await File.ReadAllTextAsync(Path.Combine(temp.Path, "Directory.Build.props")), StringComparison.Ordinal);
    }

    /// <summary>The release versioning script can preview the computed version without changing the repository.</summary>
    /// <intent>Support a safe check for what the next release would be before committing to any release action.</intent>
    /// <scenario>REPO-RELEASE-003</scenario>
    /// <behavior>When calculate-only mode is used, the script reports the computed bump and exits before validation or repo mutation.</behavior>
    [Fact]
    public async Task InvokeReleaseVersioning_CalculateOnlyReportsTargetVersion_WithoutMutatingFiles()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);

        await File.WriteAllTextAsync(
            Path.Combine(temp.Path, "src", "Test.Library", "PublicAPI.Shipped.txt"),
            """
            #nullable enable
            namespace Test.Library
            {
                public sealed class Example
                {
                    public void DoWork() { }
                }
            }
            """);

        string output = await InvokePowerShellAsync(
            temp.Path,
            """
            & ./scripts/release/Invoke-ReleaseVersioning.ps1 -CalculateOnly
            """);

        Assert.Contains("Required bump: Major", output, StringComparison.Ordinal);
        Assert.Contains("Target release version: 2.0.0", output, StringComparison.Ordinal);
        Assert.Contains("Calculation only; no files will be modified or release actions performed.", output, StringComparison.Ordinal);
        Assert.Contains("<Version>1.0.14</Version>", await File.ReadAllTextAsync(Path.Combine(temp.Path, "Directory.Build.props")), StringComparison.Ordinal);
    }

    /// <summary>Qualification includes public additions recorded in the unshipped file.</summary>
    /// <intent>Keep the producer minimum in sync with the version preview.</intent>
    /// <scenario>REPO-RELEASE-004</scenario>
    /// <behavior>A new declaration requires a minor version even when the shipped baseline is empty.</behavior>
    [Fact]
    public async Task UnshippedAddition_EnforcesMinorFloorWithEmptyShippedFile()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);
        string project = Path.Combine(temp.Path, "src", "Test.Library");
        string shipped = Path.Combine(project, "PublicAPI.Shipped.txt");
        string unshipped = Path.Combine(project, "PublicAPI.Unshipped.txt");
        await File.WriteAllTextAsync(unshipped, await File.ReadAllTextAsync(shipped));
        await File.WriteAllTextAsync(shipped, "");
        string preview = await InvokePowerShellAsync(temp.Path, "& ./scripts/release/Invoke-ReleaseVersioning.ps1 -CalculateOnly");
        Assert.Contains("Required bump: Patch", preview, StringComparison.Ordinal);
        await File.AppendAllTextAsync(unshipped, Environment.NewLine + "Test.Library.Example.GetValue() -> int");
        preview = await InvokePowerShellAsync(temp.Path, "& ./scripts/release/Invoke-ReleaseVersioning.ps1 -CalculateOnly");
        Assert.Contains("Target release version: 1.1.0", preview, StringComparison.Ordinal);
        await AssertRejectedAsync(temp.Path, "validate-public-api-versioning.ps1 -Tag v1.0.15", "1.1.0");
        await InvokePowerShellAsync(temp.Path, "& ./scripts/release/validate-public-api-versioning.ps1 -Tag v1.1.0");
        await InvokePowerShellAsync(temp.Path, "& ./scripts/release/validate-public-api-versioning.ps1 -Tag v2.0.0");
    }

    /// <summary>The effective API excludes declarations marked as removed.</summary>
    /// <intent>Classify an explicit removal as breaking and ignore nullable directives.</intent>
    /// <scenario>REPO-RELEASE-004</scenario>
    /// <behavior>Changing only the directive requires a patch, then removing a shipped declaration requires a major version.</behavior>
    [Fact]
    public async Task UnshippedRemoval_RequiresMajorVersion()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);
        string unshipped = Path.Combine(temp.Path, "src", "Test.Library", "PublicAPI.Unshipped.txt");
        await File.WriteAllTextAsync(unshipped, "#nullable disable\n");
        await InvokePowerShellAsync(temp.Path, "& ./scripts/release/validate-public-api-versioning.ps1 -Tag v1.0.15");
        await File.AppendAllTextAsync(unshipped, "*REMOVED*public Example() { }");
        await AssertRejectedAsync(temp.Path, "validate-public-api-versioning.ps1 -Tag v1.1.0", "2.0.0");
    }

    /// <summary>Release qualification requires the published baseline.</summary>
    /// <intent>Prevent skipped checks when the release history is incomplete.</intent>
    /// <scenario>REPO-RELEASE-005</scenario>
    /// <behavior>Qualification stops if no merged stable release tag is available.</behavior>
    [Fact]
    public async Task MissingBaseline_RejectsQualification()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path, createTag: false);
        await AssertRejectedAsync(temp.Path, "validate-public-api-versioning.ps1 -Tag v1.0.15", "No merged stable release tag");
    }

    /// <summary>The version calculator chooses the latest stable baseline by version.</summary>
    /// <intent>Reject stale or repeated versions regardless of the version in local props.</intent>
    /// <scenario>REPO-RELEASE-005</scenario>
    /// <behavior>Prereleases are ignored and a numeric patch beyond a single digit sorts correctly.</behavior>
    [Fact]
    public async Task LatestStableBaseline_RejectsRepeatedOrOlderVersions()
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);
        await RunProcessAsync(temp.Path, "git", "tag v1.0.9");
        await RunProcessAsync(temp.Path, "git", "tag v1.0.20");
        await RunProcessAsync(temp.Path, "git", "tag v2.0.0-preview");
        string preview = await InvokePowerShellAsync(temp.Path, "& ./scripts/release/Invoke-ReleaseVersioning.ps1 -CalculateOnly");
        Assert.Contains("Target release version: 1.0.21", preview, StringComparison.Ordinal);
        await AssertRejectedAsync(temp.Path, "validate-public-api-versioning.ps1 -Tag v1.0.20", "1.0.21");
        await AssertRejectedAsync(temp.Path, "validate-public-api-versioning.ps1 -Tag v1.0.15", "1.0.21");
    }

    /// <summary>Legacy release actions fail before modifying the checkout.</summary>
    /// <intent>Reserve tags and pushes for verified publication.</intent>
    /// <scenario>REPO-RELEASE-006</scenario>
    /// <behavior>Invocations without explicit safe switches leave props, commits and tags alone.</behavior>
    [Theory]
    [InlineData("")]
    [InlineData("-NoCommit -NoPush")]
    [InlineData("-NoTag -NoCommit")]
    public async Task LegacyReleaseActions_AreRejected(string switches)
    {
        using TemporaryDirectory temp = new();
        await InitializeReleaseRepoAsync(temp.Path);
        await AssertRejectedAsync(temp.Path, $"Invoke-ReleaseVersioning.ps1 {switches}", "Local release actions are disabled");
        await RunProcessAsync(temp.Path, "git", "diff --exit-code v1.0.14 -- Directory.Build.props");
        Assert.Equal("v1.0.14", await InvokePowerShellAsync(temp.Path, "git tag --list"));
    }

    private static async Task AssertRejectedAsync(string directory, string command, string expected)
    {
        Xunit.Sdk.XunitException failure = await Assert.ThrowsAsync<Xunit.Sdk.XunitException>(
            () => InvokePowerShellAsync(directory, $"& ./scripts/release/{command}"));
        Assert.Contains(expected, failure.Message, StringComparison.Ordinal);
    }

    private static async Task InitializeReleaseRepoAsync(string path, bool createTag = true)
    {
        Directory.CreateDirectory(Path.Combine(path, "scripts", "release"));
        Directory.CreateDirectory(Path.Combine(path, "src", "Test.Library"));

        await File.WriteAllTextAsync(
            Path.Combine(path, "Directory.Build.props"),
            """
            <Project>
              <PropertyGroup>
                <Version>1.0.14</Version>
              </PropertyGroup>
            </Project>
            """);

        await File.WriteAllTextAsync(
            Path.Combine(path, "src", "Test.Library", "Test.Library.csproj"),
            """
            <Project Sdk="Microsoft.NET.Sdk">
              <PropertyGroup>
                <TargetFramework>net10.0</TargetFramework>
              </PropertyGroup>
            </Project>
            """);

        await File.WriteAllTextAsync(
            Path.Combine(path, "src", "Test.Library", "PublicAPI.Shipped.txt"),
            """
            #nullable enable
            namespace Test.Library
            {
                public sealed class Example
                {
                    public Example() { }
                }
            }
            """);

        await File.WriteAllTextAsync(
            Path.Combine(path, "README.md"),
            "initial" + Environment.NewLine);

        string releaseScriptSource = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "..", "scripts", "release", "Invoke-ReleaseVersioning.ps1"));
        File.Copy(Path.Combine(Path.GetDirectoryName(releaseScriptSource)!, "release-policy.ps1"),
            Path.Combine(path, "scripts", "release", "release-policy.ps1"));
        await File.WriteAllTextAsync(
            Path.Combine(path, "scripts", "release", "Invoke-ReleaseVersioning.ps1"),
            await File.ReadAllTextAsync(releaseScriptSource));

        await File.WriteAllTextAsync(
            Path.Combine(path, "scripts", "release", "validate-public-api-versioning.ps1"),
            await File.ReadAllTextAsync(Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "..", "..", "..", "..", "scripts", "release", "validate-public-api-versioning.ps1"))));

        await RunProcessAsync(path, "git", "init");
        await RunProcessAsync(path, "git", "config user.email \"chatkit-tests@example.com\"");
        await RunProcessAsync(path, "git", "config user.name \"ChatKit Tests\"");
        await RunProcessAsync(path, "git", "add -A");
        await RunProcessAsync(path, "git", "commit -m \"initial release\"");
        if (createTag)
        {
            await RunProcessAsync(path, "git", "tag v1.0.14");
        }

        await File.AppendAllTextAsync(Path.Combine(path, "README.md"), "dirty" + Environment.NewLine);
    }

    private static async Task<string> InvokePowerShellAsync(string workingDirectory, string script)
    {
        using TemporaryDirectory temp = new();
        string scriptPath = Path.Combine(temp.Path, "test.ps1");
        await File.WriteAllTextAsync(
            scriptPath,
            """
            $ErrorActionPreference = 'Stop'
            Set-StrictMode -Version Latest
            """ + Environment.NewLine + script);

        ProcessStartInfo startInfo = new()
        {
            FileName = "pwsh",
            Arguments = $"-NoProfile -File \"{scriptPath}\"",
            WorkingDirectory = workingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };

        using Process process = Process.Start(startInfo)
            ?? throw new InvalidOperationException("Failed to start pwsh.");

        string stdout = await process.StandardOutput.ReadToEndAsync();
        string stderr = await process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync();

        if (process.ExitCode != 0)
        {
            throw new Xunit.Sdk.XunitException($"pwsh exited with code {process.ExitCode}.{Environment.NewLine}STDOUT:{Environment.NewLine}{stdout}{Environment.NewLine}STDERR:{Environment.NewLine}{stderr}");
        }

        return stdout.Trim();
    }

    private static async Task RunProcessAsync(string workingDirectory, string fileName, string arguments)
    {
        ProcessStartInfo startInfo = new()
        {
            FileName = fileName,
            Arguments = arguments,
            WorkingDirectory = workingDirectory,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
        };

        using Process process = Process.Start(startInfo)
            ?? throw new InvalidOperationException($"Failed to start {fileName}.");

        string stdout = await process.StandardOutput.ReadToEndAsync();
        string stderr = await process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync();

        if (process.ExitCode != 0)
        {
            throw new Xunit.Sdk.XunitException($"{fileName} {arguments} exited with code {process.ExitCode}.{Environment.NewLine}STDOUT:{Environment.NewLine}{stdout}{Environment.NewLine}STDERR:{Environment.NewLine}{stderr}");
        }
    }

    private sealed class TemporaryDirectory : IDisposable
    {
        public TemporaryDirectory()
        {
            Path = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "chatkit-dotnet-tests", Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(Path);
        }

        public string Path { get; }

        public void Dispose()
        {
            if (Directory.Exists(Path))
            {
                ResetAttributes(Path);

                for (int attempt = 0; attempt < 5; attempt++)
                {
                    try
                    {
                        Directory.Delete(Path, recursive: true);
                        return;
                    }
                    catch (UnauthorizedAccessException) when (attempt < 4)
                    {
                        global::System.Threading.Thread.Sleep(100);
                    }
                    catch (IOException) when (attempt < 4)
                    {
                        global::System.Threading.Thread.Sleep(100);
                    }
                }
            }
        }

        private static void ResetAttributes(string root)
        {
            foreach (string filePath in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
            {
                File.SetAttributes(filePath, FileAttributes.Normal);
            }
        }
    }
}
