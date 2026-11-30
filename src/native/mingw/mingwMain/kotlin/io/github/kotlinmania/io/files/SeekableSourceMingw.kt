@file:OptIn(ExperimentalForeignApi::class)

package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.IOException
import io.github.kotlinmania.windowssys.windows.win32.foundation.ERROR_FILE_NOT_FOUND
import io.github.kotlinmania.windowssys.windows.win32.foundation.GENERIC_READ
import io.github.kotlinmania.windowssys.windows.win32.foundation.INVALID_HANDLE_VALUE
import io.github.kotlinmania.windowssys.windows.win32.foundation.CloseHandle
import io.github.kotlinmania.windowssys.windows.win32.foundation.GetLastError
import io.github.kotlinmania.windowssys.windows.win32.storage.filesystem.FILE_ATTRIBUTE_NORMAL
import io.github.kotlinmania.windowssys.windows.win32.storage.filesystem.FILE_BEGIN
import io.github.kotlinmania.windowssys.windows.win32.storage.filesystem.FILE_SHARE_READ
import io.github.kotlinmania.windowssys.windows.win32.storage.filesystem.FILE_SHARE_WRITE
import io.github.kotlinmania.windowssys.windows.win32.storage.filesystem.OPEN_EXISTING
import io.github.kotlinmania.windowssys.windows.win32.storage.filesystem.CreateFileW
import kotlinx.cinterop.ByteVar
import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.UIntVar
import kotlinx.cinterop.addressOf
import kotlinx.cinterop.alloc
import kotlinx.cinterop.memScoped
import kotlinx.cinterop.ptr
import kotlinx.cinterop.readValue
import kotlinx.cinterop.toCPointer
import kotlinx.cinterop.usePinned
import kotlinx.cinterop.value
import kotlinx.cinterop.wcstr
import platform.windows.ERROR_PATH_NOT_FOUND
import platform.windows.FILE_SHARE_DELETE
import platform.windows.LARGE_INTEGER
import platform.windows.ReadFile
import platform.windows.SetFilePointerEx

internal actual fun openSeekableSourceNative(path: Path): SeekableSource {
    val handle =
        memScoped {
            CreateFileW(
                path.toString().wcstr.ptr.rawValue.toLong(),
                GENERIC_READ,
                FILE_SHARE_READ or FILE_SHARE_WRITE or FILE_SHARE_DELETE.toUInt(),
                0L,
                OPEN_EXISTING,
                FILE_ATTRIBUTE_NORMAL,
                0L,
            )
        }
    if (handle == INVALID_HANDLE_VALUE) {
        val error = GetLastError()
        if (error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND.toUInt()) {
            throw FileNotFoundException("File does not exist: $path")
        }
        throw IOException("Failed to open $path: Windows error $error")
    }
    return PositionedSource(
        read = { offset, bytes ->
            memScoped {
                val nativeHandle = checkNotNull(handle.toCPointer<ByteVar>())
                val distance = alloc<LARGE_INTEGER>()
                distance.QuadPart = offset
                // These two calls are not exposed by the published windows-sys-kotlin version.
                if (SetFilePointerEx(nativeHandle, distance.readValue(), null, FILE_BEGIN) == 0) {
                    throw IOException("Seek failed for $path: Windows error ${GetLastError()}")
                }
                val count = alloc<UIntVar>()
                val ok =
                    bytes.usePinned { pinned ->
                        ReadFile(nativeHandle, pinned.addressOf(0), bytes.size.toUInt(), count.ptr, null)
                    }
                if (ok == 0) throw IOException("Read failed for $path: Windows error ${GetLastError()}")
                count.value.toInt()
            }
        },
        closeHandle = {
            if (CloseHandle(handle) == 0) throw IOException("Close failed for $path: Windows error ${GetLastError()}")
        },
    )
}
