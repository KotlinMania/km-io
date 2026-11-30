package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.IOException
import java.io.RandomAccessFile

internal fun openSeekableSourceJvm(path: Path): SeekableSource {
    if (path.file.isDirectory) throw IOException("Cannot open a directory: $path")
    val file =
        try {
            RandomAccessFile(path.file, "r")
        } catch (error: java.io.FileNotFoundException) {
            if (!path.file.exists()) throw FileNotFoundException("File does not exist: $path")
            throw IOException("Failed to open $path", error)
        }
    return PositionedSource(
        read = { offset, bytes ->
            file.seek(offset)
            file.read(bytes).coerceAtLeast(0)
        },
        closeHandle = file::close,
    )
}
