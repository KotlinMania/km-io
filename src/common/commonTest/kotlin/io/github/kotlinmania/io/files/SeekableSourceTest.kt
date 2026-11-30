package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.Buffer
import io.github.kotlinmania.io.IOException
import io.github.kotlinmania.io.buffered
import io.github.kotlinmania.io.readString
import io.github.kotlinmania.io.tempFileName
import io.github.kotlinmania.io.writeString
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class SeekableSourceTest {
    @Test
    fun seekReadsFromTheNewPositionAndPreservesShortReadAndEof() {
        val path = Path(tempFileName())
        try {
            SystemFileSystem.sink(path).buffered().use { it.writeString("abcdef") }
            SystemFileSystem.openSeekableSource(path).use { source ->
                val buffer = Buffer()
                assertEquals(0L, source.position)
                source.seek(4)
                assertEquals(2L, source.readAtMostTo(buffer, 32))
                assertEquals("ef", buffer.readString())
                assertEquals(6L, source.position)
                assertEquals(-1L, source.readAtMostTo(buffer, 1))
                assertEquals(0L, source.readAtMostTo(buffer, 0))
                source.seek(1)
                assertEquals(3L, source.readAtMostTo(buffer, 3))
                assertEquals("bcd", buffer.readString())
                assertEquals(4L, source.position)
            }
        } finally {
            SystemFileSystem.delete(path, mustExist = false)
        }
    }

    @Test
    fun fourGibPlusTwoDoesNotWrapToOffsetTwo() {
        val path = Path(tempFileName())
        try {
            SystemFileSystem.sink(path).buffered().use { it.writeString("abcdef") }
            SystemFileSystem.openSeekableSource(path).use { source ->
                val offset = 4_294_967_298L
                source.seek(offset)
                assertEquals(-1L, source.readAtMostTo(Buffer(), 1))
                assertEquals(offset, source.position)
                assertEquals(6L, SystemFileSystem.metadataOrNull(path)?.size)
                assertFailsWith<IllegalArgumentException> { source.seek(-1) }
            }
        } finally {
            SystemFileSystem.delete(path, mustExist = false)
        }
    }

    @Test
    fun reportsMissingFilesDirectoriesAndClosedHandles() {
        val path = Path(tempFileName())
        assertFailsWith<FileNotFoundException> { SystemFileSystem.openSeekableSource(path) }
        assertFailsWith<IOException> { SystemFileSystem.openSeekableSource(SystemTemporaryDirectory) }
        try {
            SystemFileSystem.sink(path).close()
            val source = SystemFileSystem.openSeekableSource(path)
            source.close()
            source.close()
            assertFailsWith<IllegalStateException> { source.seek(0) }
            assertFailsWith<IllegalStateException> { source.readAtMostTo(Buffer(), 0) }
        } finally {
            SystemFileSystem.delete(path, mustExist = false)
        }
    }
}
