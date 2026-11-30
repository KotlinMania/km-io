@file:OptIn(ExperimentalForeignApi::class)

package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.IOException
import io.github.kotlinmania.libc.FILE
import io.github.kotlinmania.libc.unix.fseeko
import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.addressOf
import kotlinx.cinterop.usePinned
import platform.posix.ENOENT
import platform.posix.SEEK_SET
import platform.posix.errno
import platform.posix.fclose
import platform.posix.ferror
import platform.posix.fopen

internal actual fun openSeekableSourceNative(path: Path): SeekableSource {
    if (SystemFileSystem.metadataOrNull(path)?.isDirectory == true) throw IOException("Cannot open a directory: $path")
    val file = fopen(path.toString(), "rb")
    if (file == null) {
        val error = errno
        if (error == ENOENT) throw FileNotFoundException("File does not exist: $path")
        throw IOException("Failed to open $path: errno $error")
    }
    val handle = FILE(file.rawValue.toLong())
    return PositionedSource(
        read = { offset, bytes ->
            if (fseeko(handle, offset, SEEK_SET) != 0) throw IOException("Seek failed for $path: errno $errno")
            val size = bytes.usePinned { variantFread(it.addressOf(0), bytes.size.toUInt(), file).toInt() }
            if (size != bytes.size && ferror(file) != 0) throw IOException("Read failed for $path: errno $errno")
            size
        },
        closeHandle = {
            if (fclose(file) != 0) throw IOException("Close failed for $path: errno $errno")
        },
    )
}
