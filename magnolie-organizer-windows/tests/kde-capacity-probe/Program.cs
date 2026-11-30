using System.Text.Json;
using MagnolieOrganizer.Windows.Tests;

if (args.Length == 2 && args[0] == "--vectors")
    Console.WriteLine((await KdeSftpCapacityTests.RunVectorsAsync(args[1])).ToJsonString());
else
{
    await KdeSftpCapacityTests.RunAsync();
    Console.WriteLine(JsonSerializer.Serialize(new { passed = KdeSftpCapacityTests.Passed.Count,
        cases = KdeSftpCapacityTests.Passed, nativeWindows = false }));
}
