// Encode top-down BGRA frames from stdin with the Windows 10 Media Foundation H.264 sink.
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>
#include <cstdio>
#include <fcntl.h>
#include <io.h>
#include <vector>
#include <stdexcept>

using Microsoft::WRL::ComPtr;
static void check(HRESULT hr) {
    if (FAILED(hr)) throw hr;
}

static void encode(const wchar_t* path, UINT32 width, UINT32 height) {
    const DWORD stride = width * 4, length = stride * height;
    ComPtr<IMFSinkWriter> writer;
    check(MFCreateSinkWriterFromURL(path, nullptr, nullptr, &writer));
    DWORD stream = 0;
    for (bool output : {true, false}) {
        ComPtr<IMFMediaType> type;
        check(MFCreateMediaType(&type));
        check(type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video));
        check(type->SetGUID(MF_MT_SUBTYPE, output ? MFVideoFormat_H264 : MFVideoFormat_RGB32));
        check(type->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive));
        check(MFSetAttributeSize(type.Get(), MF_MT_FRAME_SIZE, width, height));
        check(MFSetAttributeRatio(type.Get(), MF_MT_FRAME_RATE, 30, 1));
        check(MFSetAttributeRatio(type.Get(), MF_MT_PIXEL_ASPECT_RATIO, 1, 1));
        if (output) {
            check(type->SetUINT32(MF_MT_AVG_BITRATE, width*height*4));
            check(writer->AddStream(type.Get(), &stream));
        } else {
            check(type->SetUINT32(MF_MT_DEFAULT_STRIDE, stride));
            check(writer->SetInputMediaType(stream, type.Get(), nullptr));
        }
    }
    check(writer->BeginWriting());
    std::vector<BYTE> frame(length);
    LONGLONG n = 0;
    for (;;) {
        const size_t got = fread(frame.data(), 1, length, stdin);
        if (!got && feof(stdin)) break;
        if (got != length) throw E_FAIL;
        ComPtr<IMFMediaBuffer> buffer;
        check(MFCreateMemoryBuffer(length, &buffer));
        BYTE* data;
        check(buffer->Lock(&data, nullptr, nullptr));
        memcpy(data, frame.data(), length);
        check(buffer->Unlock());
        check(buffer->SetCurrentLength(length));
        ComPtr<IMFSample> sample;
        check(MFCreateSample(&sample));
        check(sample->AddBuffer(buffer.Get()));
        check(sample->SetSampleTime(n * 10000000 / 30));
        check(sample->SetSampleDuration((n+1) * 10000000 / 30 - n * 10000000 / 30));
        check(writer->WriteSample(stream, sample.Get()));
        ++n;
    }
    if (!n) throw E_FAIL;
    check(writer->Finalize());
}
int wmain(int argc, wchar_t** argv) {
    if (argc != 4) return 2;
    int w = _wtoi(argv[2]), h = _wtoi(argv[3]);
    if (w < 2 || h < 2 || w > 2048 || h > 2048 || (w%2) || (h%2)) return 2;
    _setmode(_fileno(stdin), _O_BINARY);
    try {
        check(CoInitializeEx(nullptr, COINIT_MULTITHREADED));
        check(MFStartup(MF_VERSION));
        encode(argv[1], w, h);
        MFShutdown();
        CoUninitialize();
    } catch (HRESULT hr) {
        fprintf(stderr, "Media Foundation HRESULT 0x%08lx\n", static_cast<unsigned long>(hr));
        return 1;
    }
    return 0;
}
