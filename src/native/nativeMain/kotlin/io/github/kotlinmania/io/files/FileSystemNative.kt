/*
 * Copyright 2010-2023 JetBrains s.r.o. and Kotlin Programming Language contributors.
 * Use of this source code is governed by the Apache 2.0 license that can be found in the LICENSE.txt file.
 */

package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.IOException
import io.github.kotlinmania.io.RawSink
import io.github.kotlinmania.io.RawSource
import kotlinx.cinterop.CPointer
import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.toKString
import platform.posix.EACCES
import platform.posix.ENOENT
import platform.posix.FILE
import platform.posix.F_OK
import platform.posix.access
import platform.posix.errno
import platform.posix.fopen
import platform.posix.remove
import platform.posix.rmdir
import platform.posix.strerror

@OptIn(ExperimentalForeignApi::class)
public actual val SystemFileSystem: FileSystem =
    object : SystemFileSystemImpl() {
        override fun exists(path: Path): Boolean = access(path.pathString, F_OK) == 0

        @OptIn(ExperimentalForeignApi::class)
        override fun delete(path: Path, mustExist: Boolean) {
            if (!exists(path)) {
                if (mustExist) {
                    throw FileNotFoundException("File does not exist: $path")
                }
                return
            }
            if (remove(path.pathString) != 0) {
                if (errno == EACCES) {
                    if (rmdir(path.pathString) == 0) return
                }
                throw IOException("Delete failed for $path: ${strerror(errno)?.toKString()}")
            }
        }

        override fun createDirectories(path: Path, mustCreate: Boolean) {
            val metadata = metadataOrNull(path)
            if (metadata != null) {
                if (mustCreate) {
                    throw IOException("Path already exists: $path")
                }
                if (metadata.isRegularFile) {
                    throw IOException("Path already exists and it's a file: $path")
                }
                return
            }
            val paths = arrayListOf<String>()
            var p: Path? = path
            while (p != null && !exists(p)) {
                paths.add(p.toString())
                p = p.parent
            }
            paths.asReversed().forEach {
                mkdirImpl(it)
            }
        }

        override fun atomicMove(source: Path, destination: Path) {
            if (!exists(source)) {
                throw FileNotFoundException("Source does not exist: ${source.pathString}")
            }
            atomicMoveImpl(source, destination)
        }

        override fun metadataOrNull(path: Path): FileMetadata? = metadataOrNullImpl(path)

        override fun resolve(path: Path): Path {
            if (!exists(path)) throw FileNotFoundException(path.pathString)
            return Path(realpathImpl(path.pathString))
        }

        override fun openSeekableSource(path: Path): SeekableSource = openSeekableSourceNative(path)

        override fun source(path: Path): RawSource {
            val openFile: CPointer<FILE>? = fopen(path.pathString, "rb")
            if (openFile == null) {
                if (errno == ENOENT) {
                    throw FileNotFoundException("File does not exist: $path")
                }
                throw IOException("Failed to open $path with ${strerror(errno)?.toKString()}")
            }
            return FileSource(openFile)
        }

        override fun sink(path: Path, append: Boolean): RawSink {
            val openFile: CPointer<FILE> =
                fopen(path.pathString, if (append) "ab" else "wb")
                    ?: throw IOException("Failed to open $path with ${strerror(errno)?.toKString()}")
            return FileSink(openFile)
        }

        override fun list(directory: Path): Collection<Path> {
            val metadata = metadataOrNull(directory) ?: throw FileNotFoundException(directory.pathString)
            if (!metadata.isDirectory) throw IOException("Not a directory: ${directory.pathString}")
            return buildList {
                opendir(directory.pathString).use {
                    var child = it.readdir()
                    while (child != null) {
                        if (child != "." && child != "..") {
                            add(Path(directory, child))
                        }
                        child = it.readdir()
                    }
                }
            }
        }
    }

internal expect fun metadataOrNullImpl(path: Path): FileMetadata?

internal expect fun atomicMoveImpl(source: Path, destination: Path)

internal expect fun mkdirImpl(path: String)

internal expect fun realpathImpl(path: String): String

public actual open class FileNotFoundException actual constructor(
    message: String?,
) : IOException(message)

// 777 in octal, rwx for all (owner, group and others).
internal const val PermissionAllowAll: UShort = 511u

internal expect class OpaqueDirEntry : AutoCloseable {
    fun readdir(): String?

    override fun close()
}

internal expect fun opendir(path: String): OpaqueDirEntry

internal expect fun openSeekableSourceNative(path: Path): SeekableSource
