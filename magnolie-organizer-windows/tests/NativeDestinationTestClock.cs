namespace MagnolieOrganizer.Windows.Tests;

internal sealed class NativeDestinationTestClock : TimeProvider
{
    private long timestamp;

    public override long TimestampFrequency => TimeSpan.TicksPerSecond;
    private int reads;
    public override long GetTimestamp() { reads++; return timestamp; }

    private int readsAtReply = -1;

    internal void FinishPicker(Action current, bool late)
    {
        timestamp = TimeSpan.FromSeconds(60).Ticks - 1;
        var before = reads;
        current();
        TestAssert.That(reads > before, "Picker skipped the deadline check one tick before expiry.");
        timestamp += late ? TimeSpan.TicksPerSecond + 1 : 1;
        readsAtReply = reads;
    }

    internal void RequireRejection(Action reply, string code)
    {
        try { reply(); }
        catch (InvalidDataException error) when (error.Message == code)
        {
            TestAssert.That(readsAtReply >= 0 && reads > readsAtReply, "Reply did not recheck the original deadline.");
            return;
        }
        throw new InvalidOperationException("Expired native destination reply was accepted.");
    }
}
