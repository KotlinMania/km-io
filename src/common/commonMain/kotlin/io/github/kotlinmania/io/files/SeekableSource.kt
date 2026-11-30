package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.Buffer
import io.github.kotlinmania.io.IOException
import io.github.kotlinmania.io.RawSource
import io.github.kotlinmania.io.write

/** A read-only source with a byte position. Like [RawSource], it is not thread-safe. */
public interface SeekableSource : RawSource {
    /** The offset of the next byte to read, starting at zero. */
    public val position: Long

    /** Moves to an absolute byte [offset]. Seeking past EOF is allowed and does not grow the file. */
    public fun seek(offset: Long)
}

internal class PositionedSource(
    private val maxPosition: Long = Long.MAX_VALUE,
    private val read: (Long, ByteArray) -> Int,
    private val closeHandle: () -> Unit,
) : SeekableSource {
    private var closed = false
    override var position: Long = 0
        private set

    override fun seek(offset: Long) {
        check(!closed) { "Source is closed." }
        require(offset in 0..maxPosition) { "offset: $offset is outside 0..$maxPosition" }
        position = offset
    }

    override fun readAtMostTo(
        sink: Buffer,
        byteCount: Long,
    ): Long {
        check(!closed) { "Source is closed." }
        require(byteCount >= 0) { "byteCount: $byteCount" }
        if (byteCount == 0L) return 0
        if (position == maxPosition) return -1
        val bytes = ByteArray(minOf(byteCount, maxPosition - position, 8192L).toInt())
        val readCount = read(position, bytes)
        if (readCount !in 0..bytes.size) throw IOException("Invalid positioned read length: $readCount")
        if (readCount == 0) return -1
        sink.write(bytes, 0, readCount)
        position += readCount
        return readCount.toLong()
    }

    override fun close() {
        if (closed) return
        closed = true
        closeHandle()
    }
}
