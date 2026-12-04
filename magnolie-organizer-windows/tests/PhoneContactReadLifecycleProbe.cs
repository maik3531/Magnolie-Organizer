namespace MagnolieOrganizer.Windows;

// The product project excludes tests/**/*.cs. Only the portable test host
// implements this optional partial method, immediately after all initial
// shared-control checks and before the independent store binding check.
internal sealed partial class TelefonConnection
{
    internal Action? SharedSettingsSendBindingCheckpoint { get; set; }
    partial void ObserveSharedSettingsSendBinding() => SharedSettingsSendBindingCheckpoint?.Invoke();
}
