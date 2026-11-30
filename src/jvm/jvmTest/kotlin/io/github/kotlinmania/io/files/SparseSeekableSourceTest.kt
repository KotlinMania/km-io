package io.github.kotlinmania.io.files

import io.github.kotlinmania.io.Buffer
import java.io.RandomAccessFile
import java.nio.file.Files
import kotlin.test.Test
import kotlin.test.assertEquals

class SparseSeekableSourceTest {
    @Test
    fun readsAnActualRecordBeyondFourGib() {
        val file = Files.createTempFile("km-io-seekable", ".bin")
        try {
            val offset = 4_294_967_298L
            RandomAccessFile(file.toFile(), "rw").use {
                it.write(13)
                it.seek(offset)
                it.write(99)
            }
            SystemFileSystem.openSeekableSource(Path(file.toString())).use { source ->
                val buffer = Buffer()
                source.seek(offset)
                assertEquals(1L, source.readAtMostTo(buffer, 2))
                assertEquals(99, buffer.readByte().toInt())
                assertEquals(offset + 1, source.position)
                assertEquals(-1L, source.readAtMostTo(buffer, 1))
                source.seek(0)
                assertEquals(1L, source.readAtMostTo(buffer, 1))
                assertEquals(13, buffer.readByte().toInt())
            }
        } finally {
            Files.deleteIfExists(file)
        }
    }
}
