using System.Drawing.Imaging;
using System.Drawing.Drawing2D;

namespace MagnolieOrganizer.Windows;

internal static class NativeMediaPreviewDrawing
{
    internal static NativeMediaPreviewRaster Render(byte[] bytes, string kind, int side, Action current)
    {
        current();
        // No filename/extension inference and no shell thumbnail provider.
        if (kind is not ("images" or "video") || bytes.Length > NativeMediaPreviewBytes.MaximumBytes || side is not (192 or 1024))
            throw DeviceFileControl.Error("media_preview_decoder_unavailable");
        if (kind == "video")
        {
            using var frame = NativeMediaPreviewVideo.Decode(bytes, current);
            using var bitmap = new Bitmap(frame.Width, frame.Height, PixelFormat.Format32bppRgb);
            var held = bitmap.LockBits(new Rectangle(0, 0, bitmap.Width, bitmap.Height), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
            try
            {
                for (var row = 0; row < frame.Height; row++)
                    System.Runtime.InteropServices.Marshal.Copy(frame.Pixels, row * frame.Width * 4,
                        IntPtr.Add(held.Scan0, row * held.Stride), frame.Width * 4);
            }
            finally { bitmap.UnlockBits(held); }
            bitmap.RotateFlip(frame.Rotation switch {
                90 => RotateFlipType.Rotate90FlipNone, 180 => RotateFlipType.Rotate180FlipNone,
                270 => RotateFlipType.Rotate270FlipNone, _ => RotateFlipType.RotateNoneFlipNone });
            current(); return Raster(bitmap, side, current);
        }
        // Parse dimensions BEFORE invoking the platform image decoder.
        var (width, height, gifFrames) = Dimensions(bytes);
        using var input = new MemoryStream(bytes, writable: false);
        using var image = Image.FromStream(input, useEmbeddedColorManagement: false, validateImageData: true);
        current();
        if (image.Width != width || image.Height != height) throw DeviceFileControl.Error("media_preview_dimensions");
        if (gifFrames != 0)
        {
            if (image.RawFormat.Guid != ImageFormat.Gif.Guid ||
                image.GetFrameCount(FrameDimension.Time) != gifFrames)
                throw DeviceFileControl.Error("media_preview_gif");
            if (gifFrames > 1)
            {
                image.SelectActiveFrame(FrameDimension.Time, 0);
                current();
                if (image.Width != width || image.Height != height)
                    throw DeviceFileControl.Error("media_preview_dimensions");
            }
            return Raster(image, side, current);
        }
        if (image.PropertyIdList.Contains(0x112))
        {
            var value = image.GetPropertyItem(0x112)?.Value;
            var orientation = value is { Length: >= 2 } ? BitConverter.ToUInt16(value) : 1;
            image.RotateFlip(orientation switch {
                2 => RotateFlipType.RotateNoneFlipX, 3 => RotateFlipType.Rotate180FlipNone, 4 => RotateFlipType.Rotate180FlipX,
                5 => RotateFlipType.Rotate90FlipX, 6 => RotateFlipType.Rotate90FlipNone, 7 => RotateFlipType.Rotate270FlipX,
                8 => RotateFlipType.Rotate270FlipNone, _ => RotateFlipType.RotateNoneFlipNone });
        }
        return Raster(image, side, current);
    }

    private static NativeMediaPreviewRaster Raster(Image image, int side, Action current)
    {
        var scale = Math.Min(1.0, (double)side / Math.Max(image.Width, image.Height));
        using var raster = new Bitmap(Math.Max(1, (int)(image.Width * scale)), Math.Max(1, (int)(image.Height * scale)), PixelFormat.Format24bppRgb);
        using (var graphics = Graphics.FromImage(raster))
        {
            graphics.Clear(Color.White); graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
            graphics.DrawImage(image, 0, 0, raster.Width, raster.Height);
        }
        current(); using var output = new MemoryStream(); raster.Save(output, ImageFormat.Jpeg); current();
        if (output.Length > 512 * 1024) throw DeviceFileControl.Error("media_preview_raster_bound");
        return new("image/jpeg", raster.Width, raster.Height, Convert.ToBase64String(output.GetBuffer(), 0, (int)output.Length));
    }

    // MIME identification only sees a prefix. Walk the entire GIF before GDI+.
    private static (int Width, int Height, int Frames) GifDimensions(byte[] bytes)
    {
        static InvalidDataException Invalid() => DeviceFileControl.Error("media_preview_gif");
        int Word(int index) => bytes[index] | (bytes[index + 1] << 8);
        static int Colors(int flags) => (flags & 128) == 0 ? 0 : 2 << (flags & 7);
        if (bytes.Length is < 14 or > 4 * 1024 * 1024) throw Invalid();
        int width = Word(6), height = Word(8);
        if (width is < 1 or > 4096 || height is < 1 or > 4096 || width * height > 4_000_000)
            throw Invalid();
        int global = Colors(bytes[10]), offset = 13 + 3 * global, frames = 0;
        bool control = false;
        int transparent = -1;
        int Next() => offset < bytes.Length ? bytes[offset++] : throw Invalid();
        void Skip(int count)
        {
            if (count > bytes.Length - offset) throw Invalid();
            offset += count;
        }
        while (offset < bytes.Length)
        {
            var marker = Next();
            if (marker == 0x3b)
            {
                if (offset != bytes.Length || frames == 0 || control) throw Invalid();
                return (width, height, frames);
            }
            if (marker == 0x21)
            {
                var label = Next();
                if (label == 0xf9)
                {
                    if (control || Next() != 4) throw Invalid();
                    var flags = Next();
                    if ((flags & 0xe0) != 0 || ((flags >> 2) & 7) > 3) throw Invalid();
                    Skip(2);
                    var index = Next();
                    transparent = (flags & 1) != 0 ? index : -1;
                    if (Next() != 0) throw Invalid();
                    control = true;
                    continue;
                }
                if (label == 0xff)
                {
                    if (Next() != 11) throw Invalid();
                    Skip(11);
                }
                else if (label != 0xfe) throw Invalid();
            }
            else if (marker == 0x2c)
            {
                int start = offset;
                Skip(9);
                int w = Word(start + 4), h = Word(start + 6), flags = bytes[start + 8];
                if (w == 0 || h == 0 || Word(start) + w > width || Word(start + 2) + h > height ||
                    (flags & 0x18) != 0 || ++frames > 48 || frames * width * height > 16_000_000)
                    throw Invalid();
                var local = Colors(flags);
                var colors = local == 0 ? global : local;
                if (colors == 0 || transparent >= colors) throw Invalid();
                Skip(3 * local);
                if (Next() is < 2 or > 8 || offset >= bytes.Length || bytes[offset] == 0) throw Invalid();
                control = false;
                transparent = -1;
            }
            else throw Invalid();
            // Image data, comment or application data: require a zero terminator.
            int length;
            while ((length = Next()) != 0) Skip(length);
        }
        throw Invalid();
    }

    private static (int Width, int Height, int GifFrames) Dimensions(byte[] bytes)
    {
        if (bytes.AsSpan().StartsWith("GIF87a"u8) || bytes.AsSpan().StartsWith("GIF89a"u8))
            return GifDimensions(bytes);
        int width = 0, height = 0;
        if (bytes.Length >= 24 && bytes.AsSpan(0, 16).SequenceEqual(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10, 0, 0, 0, 13, 73, 72, 68, 82 }))
        {
            width = System.Buffers.Binary.BinaryPrimitives.ReadInt32BigEndian(bytes.AsSpan(16, 4));
            height = System.Buffers.Binary.BinaryPrimitives.ReadInt32BigEndian(bytes.AsSpan(20, 4));
        }
        else if (bytes.Length >= 4 && bytes[0] == 255 && bytes[1] == 216)
        {
            var offset = 2;
            while (offset < Math.Min(bytes.Length, 1024 * 1024))
            {
                if (bytes[offset] != 255) break;
                while (offset < bytes.Length && bytes[offset] == 255) offset++;
                if (offset >= bytes.Length) break;
                var marker = bytes[offset++];
                if (marker is 0 or 0xd9 or 0xda) break;
                if (marker == 1 || marker is >= 0xd0 and <= 0xd8) continue;
                if (offset + 2 > bytes.Length) break;
                var size = (bytes[offset] << 8) | bytes[offset + 1];
                if (size < 2 || size > bytes.Length - offset) break;
                if ((marker is >= 0xc0 and <= 0xc3 or >= 0xc5 and <= 0xc7 or >= 0xc9 and <= 0xcb or >= 0xcd and <= 0xcf) && size >= 8)
                { height = (bytes[offset + 3] << 8) | bytes[offset + 4]; width = (bytes[offset + 5] << 8) | bytes[offset + 6]; break; }
                offset += size;
            }
        }
        if (width is < 1 or > 32768 || height is < 1 or > 32768 || (long)width * height > 24000000)
            throw DeviceFileControl.Error("media_preview_dimensions");
        return (width, height, 0);
    }
}
