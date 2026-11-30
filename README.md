# km-io

[![Kotlin Alpha](https://kotl.in/badges/alpha.svg)](https://kotlinlang.org/docs/components-stability.html)
[![GitHub license](https://img.shields.io/github/license/KotlinMania/km-io)](LICENSE)
[![Kotlin](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2FKotlinMania%2Fkm-io%2Fmain%2Fgradle%2Flibs.versions.toml&query=%24.versions.kotlin&label=kotlin&color=blue&logo=kotlin)](https://kotlinlang.org)

A multiplatform Kotlin library providing basic IO primitives. `km-io` is a fork of
[kotlinx-io](https://github.com/Kotlin/kotlinx-io), which is in turn based on
[Okio](https://github.com/square/okio) but does not preserve backward compatibility with it.

## Overview
**km-io** is built around `Buffer` - a mutable sequence of bytes.

`Buffer` works like a queue, allowing to read data from its head or to write data to its tail.
`Buffer` provides functions to read and write data of different built-in types, and to copy data to or from other `Buffer`s.
Depending on the target platform, extension functions allowing data exchange with platform-specific types are also available.

A `Buffer` consists of segments organized as a linked list: segments allow reducing memory allocations during the buffer's expansion and copy,
with the latter achieved by delegating or sharing the ownership over the underlying buffer's segments with other buffers.

**km-io** provides interfaces representing data sources and destinations - `Source` and `Sink`,
and in addition to the *mutable* `Buffer` the library also provides an *immutable* sequence of bytes - `ByteString`.

An experimental filesystem support is shipped under the `io.github.kotlinmania.io.files` package,
which includes the `FileSystem` interface and its default implementation - `SystemFileSystem`.

`FileSystem` provides basic operations for working with files and directories, which are represented by yet another class under the same package - `Path`.

`km-io` ships as a single artifact. Its packages are:
- `io.github.kotlinmania.io` - IO primitives (`Buffer`, `Source`, `Sink`);
- `io.github.kotlinmania.io.bytestring` - `ByteString`;
- `io.github.kotlinmania.io.files` - filesystem support;
- `io.github.kotlinmania.io.unsafe` - unsafe buffer and byte string access.

## Seeking within a file

Use `SystemFileSystem.openSeekableSource(path)` when you need to read a file
header, jump to a record, or reread a region without loading the entire file.
Close the source with `use`; its position is an absolute byte offset.

```kotlin
import io.github.kotlinmania.io.Buffer
import io.github.kotlinmania.io.files.Path
import io.github.kotlinmania.io.files.SystemFileSystem

SystemFileSystem.openSeekableSource(Path("example.bin")).use { source ->
    source.seek(4096L)
    val bytes = Buffer()
    val count = source.readAtMostTo(bytes, 32L) // May be short; -1 means EOF.
}
```

Node.js (Kotlin/JS and Wasm/JS) supports exact offsets through
`Number.MAX_SAFE_INTEGER`; browser builds have no host filesystem.
Wasm/WASI requires a host-preopened directory with read and seek rights.
Seeking past EOF does not extend the file. Do not seek an underlying source
while using a buffered wrapper that may still contain earlier bytes.

## Using in your projects

> Note that the library is experimental, and the API is subject to change.

### Gradle

Make sure that you have `mavenCentral()` in the list of repositories:
```kotlin
repositories {
    mavenCentral()
}
```

Add the library to dependencies:
```kotlin
dependencies {
    implementation("io.github.kotlinmania:km-io:0.5.0")
}
```

In multiplatform projects, add a dependency to the `commonMain` source set dependencies:
```kotlin
kotlin {
    sourceSets {
        commonMain {
            dependencies {
                implementation("io.github.kotlinmania:km-io:0.5.0")
            }
        }
    }
}
```

### Maven

Add the library to dependencies:
```xml
<dependency>
    <groupId>io.github.kotlinmania</groupId>
    <artifactId>km-io-jvm</artifactId>
    <version>0.5.0</version>
</dependency>
```

### Android

`km-io` is compatible with Android 7.0+ (API level 24+, compiled against API level 34) and ships both an Android KMP library target and Android Native (`androidNativeArm64` and `androidNativeX64`) targets, verified against hardware-accelerated Android emulators and host unit tests in CI and before every release.

### Segment pooling

As an optimization, `Buffer`'s segments are pooled across all supported platforms (JVM, Android, Native, JS, and Wasm),
meaning that everytime a buffer needs a new segment,
an attempt will be made to take a pre-allocated segment from a pool,
and if the pool is empty, only then a new segment will be created.
Everytime a segment is no longer needed, it will be placed back into a pool (unless the pool is already full), with reference-counted copy tracking so shared segments are recycled once all copies are released.

On JVM, Android, and Native, the segment pool has a two-level lock-free structure with per-thread striped first-level buckets (64 KiB per bucket) and a larger second-level backup pool (on JS and Wasm, a single-threaded 64 KiB first-level pool is used). While the first-level pool sizing is fixed,
the size of the second-level pool on JVM and Android can be adjusted using the `io.github.kotlinmania.io.pool.size.bytes` system property.
The property accepts numeric values only.
On Android, the second-level pool size is `0` by default;
for all other JVM and Native environments it is `4194304` (4 megabytes) by default.

While the size could be changed using the system property, it is necessary to note that its value will be read during
the pool initialization, and later changes of the property will not affect the pool size.
In other words, the property has to be updated before any calls to the `km-io` API.

On JVM, the easiest way to achieve that is to supply the property value via command line JVM flag
(`-Pio.github.kotlinmania.io.pool.size.bytes=XXX`).

On Android, it is a bit trickier. One of the ways to set up the property before running any `km-io`-related code
is by overriding `Application.onCreate` and setting the property there:
```kotlin
package org.example

import android.app.Application

class MySegmentHungryApp : Application() {
    override fun onCreate() {
        System.setProperty("io.github.kotlinmania.io.pool.size.bytes", "2097152" /* or whatever value suites your case */)
        super.onCreate()
    }
}
```

Then, the application class needs to be explicitly registered in the manifest:

```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    xmlns:tools="http://schemas.android.com/tools">

    <application
       android:name="org.example.MySegmentHungryApp"
       ...
    >

    </application>
</manifest>
```

## Contributing

Read the [Contributing Guidelines](CONTRIBUTING.md).

## License
km-io is licensed under the [Apache 2.0 License](LICENSE).

## Credits

km-io is a fork of [kotlinx-io](https://github.com/Kotlin/kotlinx-io) by JetBrains and the
Kotlin community — thanks to everyone who built the library this work stands on.

An honorable mention goes to the developers of [Okio](https://square.github.io/okio/)
that served as the foundation for kotlinx-io, and to [Jesse Wilson](https://github.com/swankjesse),
for the help with `Okio` adaption, his suggestions, assistance and guidance with kotlinx-io development.
