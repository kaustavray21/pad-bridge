// Konkatter's cameras for Windows 11. Windows' camera service loads this DLL for the apps that
// use one. It only shows pictures that `padbridge camera` sends through a pipe: 1280x720 NV12,
// one after the other. The pipe is open exactly while an app uses the camera, which is how
// Konkatter knows. Without Konkatter the picture is black.
#include <initguid.h>
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mferror.h>
#include <ks.h>
#include <ksmedia.h>

static const UINT32 WIDTH = 1280, HEIGHT = 720, FPS = 30;
static const DWORD PICTURE = WIDTH * HEIGHT * 3 / 2;
static const DWORD REPEAT_MS = 250;  // without a new picture the last one is sent again
static const int WAITING = 32;

// {2F0C1E0A-6C43-4B8E-9B1D-50AD0B71D6E1} and ...E2
static const GUID CAMERAS[2] = {
    {0x2f0c1e0a, 0x6c43, 0x4b8e, {0x9b, 0x1d, 0x50, 0xad, 0x0b, 0x71, 0xd6, 0xe1}},
    {0x2f0c1e0a, 0x6c43, 0x4b8e, {0x9b, 0x1d, 0x50, 0xad, 0x0b, 0x71, 0xd6, 0xe2}},
};
static const wchar_t *const PIPES[2] = {
    L"\\\\.\\pipe\\PadBridge.Camera.auto", L"\\\\.\\pipe\\PadBridge.Camera.tablet"};

// What the compiler's headers do not have yet
static const GUID STREAM_SHARED = {0x1cb378e9, 0xb279, 0x41d4, {0xaf, 0x97, 0x34, 0xa2, 0x43, 0xe6, 0x83, 0x20}};
static const GUID STREAM_KINDS = {0x17145fd1, 0x1b2b, 0x423c, {0x80, 0x01, 0x2b, 0x68, 0x33, 0xed, 0x35, 0x88}};
static const GUID STREAM_CATEGORY = {0x2939e7b8, 0xa62e, 0x4579, {0xb6, 0x74, 0xd4, 0x07, 0x3d, 0xfa, 0xbb, 0xba}};
static const GUID STREAM_ID = {0x11bd5120, 0xd124, 0x446b, {0x88, 0xe6, 0x17, 0x06, 0x02, 0x57, 0xff, 0xf9}};
static const GUID CAPTURE_PIN = {0xfb6c4281, 0x0353, 0x11d1, {0x90, 0x5f, 0x00, 0x00, 0xc0, 0xcc, 0x16, 0xba}};
static const GUID IID_Stream2 = {0xc5bc37d6, 0x75c7, 0x46a1, {0xa1, 0x32, 0x81, 0xb5, 0xf7, 0x23, 0xc2, 0x0f}};
static const GUID IID_AllocatorControl = {0xda62b958, 0x3a38, 0x4a97, {0xbd, 0x27, 0x14, 0x9c, 0x64, 0x0c, 0x07, 0x71}};
static const GUID IID_Allocator = {0x86cbc910, 0xe533, 0x4751, {0x8e, 0x3b, 0xf1, 0x9b, 0x5b, 0x80, 0x6a, 0x03}};
static const GUID IID_Ks = {0x28f54685, 0x06fd, 0x11d2, {0xb2, 0x7a, 0x00, 0xa0, 0xc9, 0x22, 0x31, 0x96}};

static const GUID PROFILES = {0x36ebdc44, 0xb12c, 0x441b, {0x89, 0xf4, 0x08, 0xb2, 0xf4, 0x1a, 0x9c, 0xfc}};
static const GUID LEGACY_PROFILE = {0xb4894d81, 0x62b7, 0x4eec, {0x87, 0x40, 0x80, 0x65, 0x8c, 0x4a, 0x9d, 0x3e}};

enum State { STOPPED = 0, PAUSED = 1, RUNNING = 2 };

struct Stream2 : IMFMediaStream {
    virtual HRESULT STDMETHODCALLTYPE SetStreamState(State state) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetStreamState(State *state) = 0;
};
struct Allocator : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SetDirectXManager(IUnknown *manager) = 0;
    virtual HRESULT STDMETHODCALLTYPE UninitializeSampleAllocator() = 0;
    virtual HRESULT STDMETHODCALLTYPE InitializeSampleAllocator(DWORD count, IMFMediaType *type) = 0;
    virtual HRESULT STDMETHODCALLTYPE AllocateSample(IMFSample **sample) = 0;
};
struct AllocatorControl : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SetDefaultAllocator(DWORD stream, IUnknown *allocator) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetAllocatorUsage(DWORD stream, DWORD *input, int *usage) = 0;
};
struct KsControl : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE KsProperty(void *, ULONG, void *, ULONG, ULONG *) = 0;
    virtual HRESULT STDMETHODCALLTYPE KsMethod(void *, ULONG, void *, ULONG, ULONG *) = 0;
    virtual HRESULT STDMETHODCALLTYPE KsEvent(void *, ULONG, void *, ULONG, ULONG *) = 0;
};

struct Profile : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE GetProfileId(void *id) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddProfileFilter(UINT32 stream, LPCWSTR filter) = 0;
};
struct ProfileCollection : IUnknown {
    virtual DWORD STDMETHODCALLTYPE GetProfileCount() = 0;
    virtual HRESULT STDMETHODCALLTYPE GetProfile(DWORD index, Profile **out) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddProfile(Profile *profile) = 0;
};
extern "C" HRESULT WINAPI MFCreateSensorProfile(REFGUID type, UINT32 index, LPCWSTR limits, Profile **out);
extern "C" HRESULT WINAPI MFCreateSensorProfileCollection(ProfileCollection **out);

static LONG objects_;

#define TRY(call) do { HRESULT hr_ = (call); if (FAILED(hr_)) return hr_; } while (0)
#define CALL(type) type STDMETHODCALLTYPE

template <class T> static void drop(T *&pointer) {
    T *old = pointer;
    pointer = nullptr;
    if (old) old->Release();
}

struct Lock {
    CRITICAL_SECTION &section;
    explicit Lock(CRITICAL_SECTION &s) : section(s) { EnterCriticalSection(&section); }
    ~Lock() { LeaveCriticalSection(&section); }
};

// Without the C++ library, which would be much larger than this. `new` gives nullptr on failure.
struct Counted {
    static void *operator new(size_t size) noexcept { return HeapAlloc(GetProcessHeap(), 0, size); }
    static void operator delete(void *memory) { HeapFree(GetProcessHeap(), 0, memory); }

    LONG count = 1;
    Counted() { InterlockedIncrement(&objects_); }
    virtual ~Counted() { InterlockedDecrement(&objects_); }
    ULONG add() { return InterlockedIncrement(&count); }
    ULONG release() {
        ULONG left = InterlockedDecrement(&count);
        if (!left) delete this;
        return left;
    }
};
#define REFERENCES \
    CALL(ULONG) AddRef() override { return add(); } \
    CALL(ULONG) Release() override { return release(); }
#define ANSWER(iid, type) if (riid == (iid)) { *out = static_cast<type *>(this); add(); return S_OK; }

// Both the source and its stream have a queue of events.
struct Events {
    CRITICAL_SECTION section;
    IMFMediaEventQueue *queue = nullptr;
    Events() { InitializeCriticalSection(&section); }
    ~Events() { drop(queue); DeleteCriticalSection(&section); }
    HRESULT get(IMFMediaEventQueue **out) {
        Lock lock(section);
        if (!queue) return MF_E_SHUTDOWN;
        queue->AddRef();
        *out = queue;
        return S_OK;
    }
    HRESULT say(MediaEventType type, IUnknown *about) {
        Lock lock(section);
        return queue ? queue->QueueEventParamUnk(type, GUID_NULL, S_OK, about) : MF_E_SHUTDOWN;
    }
    HRESULT say_time(MediaEventType type) {
        PROPVARIANT now;
        PropVariantInit(&now);
        now.vt = VT_I8;
        now.hVal.QuadPart = MFGetSystemTime();
        Lock lock(section);
        return queue ? queue->QueueEventParamVar(type, GUID_NULL, S_OK, &now) : MF_E_SHUTDOWN;
    }
    void end() {
        Lock lock(section);
        if (queue) queue->Shutdown();
        drop(queue);
    }
};
#define EVENTS \
    CALL(HRESULT) GetEvent(DWORD flags, IMFMediaEvent **event) override { \
        IMFMediaEventQueue *q; TRY(events.get(&q)); HRESULT hr = q->GetEvent(flags, event); q->Release(); return hr; } \
    CALL(HRESULT) BeginGetEvent(IMFAsyncCallback *callback, IUnknown *state) override { \
        IMFMediaEventQueue *q; TRY(events.get(&q)); HRESULT hr = q->BeginGetEvent(callback, state); q->Release(); return hr; } \
    CALL(HRESULT) EndGetEvent(IMFAsyncResult *result, IMFMediaEvent **event) override { \
        IMFMediaEventQueue *q; TRY(events.get(&q)); HRESULT hr = q->EndGetEvent(result, event); q->Release(); return hr; } \
    CALL(HRESULT) QueueEvent(MediaEventType type, REFGUID extended, HRESULT status, const PROPVARIANT *value) override { \
        IMFMediaEventQueue *q; TRY(events.get(&q)); HRESULT hr = q->QueueEventParamVar(type, extended, status, value); q->Release(); return hr; }

static HRESULT describe_stream(IMFAttributes *to) {
    TRY(to->SetGUID(STREAM_CATEGORY, CAPTURE_PIN));
    TRY(to->SetUINT32(STREAM_ID, 0));
    TRY(to->SetUINT32(STREAM_SHARED, 1));
    return to->SetUINT32(STREAM_KINDS, 1);  // a colour picture
}

static HRESULT describe_source(IMFAttributes *to) {
    ProfileCollection *all;
    Profile *legacy = nullptr;
    TRY(MFCreateSensorProfileCollection(&all));
    HRESULT hr = MFCreateSensorProfile(LEGACY_PROFILE, 0, nullptr, &legacy);
    if (SUCCEEDED(hr)) hr = legacy->AddProfileFilter(0, L"((RES==;FRT<=30,1;SUT==))");
    if (SUCCEEDED(hr)) hr = all->AddProfile(legacy);
    if (SUCCEEDED(hr)) hr = to->SetUnknown(PROFILES, all);
    drop(legacy);
    drop(all);
    return hr;
}

static HRESULT make_type(IMFMediaType **out) {
    IMFMediaType *type;
    TRY(MFCreateMediaType(&type));
    type->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    type->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_NV12);
    type->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive);
    type->SetUINT32(MF_MT_ALL_SAMPLES_INDEPENDENT, TRUE);
    type->SetUINT32(MF_MT_FIXED_SIZE_SAMPLES, TRUE);
    type->SetUINT32(MF_MT_SAMPLE_SIZE, PICTURE);
    type->SetUINT32(MF_MT_DEFAULT_STRIDE, WIDTH);
    type->SetUINT64(MF_MT_FRAME_SIZE, ((UINT64)WIDTH << 32) | HEIGHT);
    type->SetUINT64(MF_MT_FRAME_RATE, ((UINT64)FPS << 32) | 1);
    type->SetUINT64(MF_MT_PIXEL_ASPECT_RATIO, ((UINT64)1 << 32) | 1);
    type->SetUINT32(MF_MT_AVG_BITRATE, PICTURE * 8 * FPS);
    *out = type;
    return S_OK;
}

struct Stream final : Counted, Stream2 {
    Events events;
    CRITICAL_SECTION section;
    CRITICAL_SECTION turning;  // one start or stop at a time
    IMFMediaSource *parent = nullptr;  // not counted: the source ends its stream first
    IMFStreamDescriptor *descriptor = nullptr;
    IMFAttributes *attributes = nullptr;
    IMFMediaType *type = nullptr;
    Allocator *allocator = nullptr;
    State state = STOPPED;
    HANDLE thread = nullptr, stop = nullptr, asked = nullptr;
    const wchar_t *pipe_name;
    IUnknown *waiting[WAITING];
    int first = 0, pending = 0;
    BYTE *shown = nullptr, *coming = nullptr;  // only the thread uses them

    explicit Stream(int camera) : pipe_name(PIPES[camera]) {
        InitializeCriticalSection(&section);
        InitializeCriticalSection(&turning);
    }
    ~Stream() override {
        halt();
        drop(descriptor); drop(attributes); drop(type); drop(allocator);
        if (stop) CloseHandle(stop);
        if (asked) CloseHandle(asked);
        HeapFree(GetProcessHeap(), 0, shown);
        HeapFree(GetProcessHeap(), 0, coming);
        DeleteCriticalSection(&turning);
        DeleteCriticalSection(&section);
    }

    HRESULT create(IMFMediaSource *source) {
        parent = source;
        stop = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        asked = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        shown = (BYTE *)HeapAlloc(GetProcessHeap(), 0, PICTURE);
        coming = (BYTE *)HeapAlloc(GetProcessHeap(), 0, PICTURE);
        if (!stop || !asked || !shown || !coming) return E_OUTOFMEMORY;
        TRY(MFCreateEventQueue(&events.queue));
        TRY(MFCreateAttributes(&attributes, 4));
        TRY(describe_stream(attributes));
        TRY(make_type(&type));
        TRY(MFCreateStreamDescriptor(0, 1, &type, &descriptor));
        IMFMediaTypeHandler *handler;
        TRY(descriptor->GetMediaTypeHandler(&handler));
        HRESULT hr = handler->SetCurrentMediaType(type);
        handler->Release();
        TRY(hr);
        return describe_stream(descriptor);
    }

    CALL(HRESULT) QueryInterface(REFIID riid, void **out) override {
        if (!out) return E_POINTER;
        ANSWER(IID_IUnknown, Stream2)
        ANSWER(IID_IMFMediaEventGenerator, IMFMediaEventGenerator)
        ANSWER(IID_IMFMediaStream, IMFMediaStream)
        ANSWER(IID_Stream2, Stream2)
        *out = nullptr;
        return E_NOINTERFACE;
    }
    REFERENCES
    EVENTS

    CALL(HRESULT) GetMediaSource(IMFMediaSource **out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock lock(section);
        if (!parent) return MF_E_SHUTDOWN;
        parent->AddRef();
        *out = parent;
        return S_OK;
    }
    CALL(HRESULT) GetStreamDescriptor(IMFStreamDescriptor **out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock lock(section);
        if (!parent) return MF_E_SHUTDOWN;
        descriptor->AddRef();
        *out = descriptor;
        return S_OK;
    }
    CALL(HRESULT) RequestSample(IUnknown *token) override {
        Lock lock(section);
        if (!parent) return MF_E_SHUTDOWN;
        if (state != RUNNING) return MF_E_INVALIDREQUEST;
        if (pending == WAITING) return MF_E_NOTACCEPTING;
        if (token) token->AddRef();
        waiting[(first + pending++) % WAITING] = token;
        SetEvent(asked);
        return S_OK;
    }
    CALL(HRESULT) SetStreamState(State wanted) override {
        {
            Lock lock(section);
            if (!parent) return MF_E_SHUTDOWN;
            if (wanted == state) return S_OK;
            if (wanted == PAUSED) {
                if (state != RUNNING) return MF_E_INVALID_STATE_TRANSITION;
                state = PAUSED;
                return S_OK;
            }
        }
        if (wanted == RUNNING) return begin();
        if (wanted != STOPPED) return MF_E_INVALID_STATE_TRANSITION;
        halt();
        return S_OK;
    }
    CALL(HRESULT) GetStreamState(State *out) override {
        if (!out) return E_POINTER;
        Lock lock(section);
        if (!parent) return MF_E_SHUTDOWN;
        *out = state;
        return S_OK;
    }

    HRESULT set_allocator(IUnknown *unknown) {
        Lock lock(section);
        if (!parent) return MF_E_SHUTDOWN;
        if (state == RUNNING) return MF_E_INVALIDREQUEST;
        drop(allocator);
        return unknown ? unknown->QueryInterface(IID_Allocator, (void **)&allocator) : S_OK;
    }

    HRESULT begin() {
        Lock turn(turning);
        Lock lock(section);
        if (!parent) return MF_E_SHUTDOWN;
        if (!thread) {
            if (allocator) TRY(allocator->InitializeSampleAllocator(10, type));
            ResetEvent(stop);
            thread = CreateThread(nullptr, 0, work, this, 0, nullptr);
            if (!thread) return HRESULT_FROM_WIN32(GetLastError());
        }
        state = RUNNING;
        return S_OK;
    }
    void halt() {
        Lock turn(turning);
        HANDLE ending;
        {
            Lock lock(section);
            state = STOPPED;
            ending = thread;
            thread = nullptr;
            SetEvent(stop);
        }
        if (ending) {
            WaitForSingleObject(ending, INFINITE);  // it never waits for anything but `stop`
            CloseHandle(ending);
        }
        Lock lock(section);
        for (; pending; pending--, first = (first + 1) % WAITING)
            if (waiting[first]) waiting[first]->Release();
        if (ending && allocator) allocator->UninitializeSampleAllocator();
    }
    void shutdown() {
        halt();
        {
            Lock lock(section);
            parent = nullptr;
        }
        events.end();
    }

    void black() {
        memset(shown, 16, WIDTH * HEIGHT);
        memset(shown + WIDTH * HEIGHT, 128, WIDTH * HEIGHT / 2);
    }

    HRESULT fill(IMFSample *sample) {
        IMFMediaBuffer *buffer;
        TRY(sample->GetBufferByIndex(0, &buffer));
        IMF2DBuffer *plane = nullptr;
        HRESULT hr;
        if (SUCCEEDED(buffer->QueryInterface(IID_IMF2DBuffer, (void **)&plane))) {
            BYTE *to;
            LONG pitch;
            hr = plane->Lock2D(&to, &pitch);
            if (SUCCEEDED(hr)) {
                for (UINT32 y = 0; y < HEIGHT * 3 / 2; y++)
                    memcpy(to + (LONG_PTR)y * pitch, shown + y * WIDTH, WIDTH);
                plane->Unlock2D();
            }
            plane->Release();
        } else {
            BYTE *to;
            DWORD size;
            hr = buffer->Lock(&to, &size, nullptr);
            if (SUCCEEDED(hr)) {
                if (size >= PICTURE) memcpy(to, shown, PICTURE);
                else hr = MF_E_BUFFERTOOSMALL;
                buffer->Unlock();
            }
        }
        if (SUCCEEDED(hr)) buffer->SetCurrentLength(PICTURE);
        buffer->Release();
        return hr;
    }

    HRESULT make_sample(IMFSample **out) {
        if (allocator) return allocator->AllocateSample(out);
        IMFMediaBuffer *buffer;
        TRY(MFCreateMemoryBuffer(PICTURE, &buffer));
        HRESULT hr = MFCreateSample(out);
        if (SUCCEEDED(hr)) hr = (*out)->AddBuffer(buffer);
        buffer->Release();
        return hr;
    }

    // Gives the app that asked first the current picture. False when nobody asked.
    bool deliver() {
        IUnknown *token;
        {
            Lock lock(section);
            if (!pending || state != RUNNING) return false;
            token = waiting[first];
            first = (first + 1) % WAITING;
            pending--;
        }
        IMFSample *sample = nullptr;
        HRESULT hr = make_sample(&sample);
        if (SUCCEEDED(hr)) hr = fill(sample);
        if (SUCCEEDED(hr)) {
            sample->SetSampleTime(MFGetSystemTime());
            sample->SetSampleDuration(10000000 / FPS);
            if (token) sample->SetUnknown(MFSampleExtension_Token, token);
            events.say(MEMediaSample, sample);
        }
        if (sample) sample->Release();
        if (token) token->Release();
        return true;
    }

    static DWORD WINAPI work(void *self) {
        static_cast<Stream *>(self)->run();
        return 0;
    }

    void run() {
        HANDLE pipe = INVALID_HANDLE_VALUE;
        OVERLAPPED io = {};
        io.hEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        DWORD got = 0;
        bool reading = false, fresh = false;
        ULONGLONG last = GetTickCount64(), tried = 0;
        black();
        while (io.hEvent) {
            ULONGLONG now = GetTickCount64();
            if (pipe == INVALID_HANDLE_VALUE && now - tried >= REPEAT_MS) {
                tried = now;
                // The other side may learn who this is, but not act as the camera service.
                pipe = CreateFileW(pipe_name, GENERIC_READ, 0, nullptr, OPEN_EXISTING,
                    FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, nullptr);
                got = 0;
            }
            if (pipe != INVALID_HANDLE_VALUE && !reading) {
                ResetEvent(io.hEvent);
                reading = ReadFile(pipe, coming + got, PICTURE - got, nullptr, &io) ||
                    GetLastError() == ERROR_IO_PENDING;
                if (!reading) {
                    CloseHandle(pipe);
                    pipe = INVALID_HANDLE_VALUE;
                    black();
                }
            }
            if ((fresh || now - last >= REPEAT_MS) && deliver()) {
                fresh = false;
                last = now;
            }
            HANDLE wake[3] = {stop, asked, io.hEvent};
            DWORD woke = WaitForMultipleObjects(reading ? 3 : 2, wake, FALSE, 50);
            if (woke == WAIT_OBJECT_0 || woke == WAIT_FAILED) break;
            if (woke != WAIT_OBJECT_0 + 2) continue;
            DWORD size = 0;
            reading = false;
            if (!GetOverlappedResult(pipe, &io, &size, FALSE) || !size) {
                CloseHandle(pipe);
                pipe = INVALID_HANDLE_VALUE;
                black();
                continue;
            }
            got += size;
            if (got == PICTURE) {
                BYTE *swap = shown;
                shown = coming;
                coming = swap;
                got = 0;
                fresh = true;
            }
        }
        if (pipe != INVALID_HANDLE_VALUE) {
            if (reading) {
                DWORD size;
                CancelIoEx(pipe, &io);
                GetOverlappedResult(pipe, &io, &size, TRUE);
            }
            CloseHandle(pipe);
        }
        if (io.hEvent) CloseHandle(io.hEvent);
    }
};

struct Source final : Counted, IMFMediaSourceEx, IMFGetService, AllocatorControl, KsControl {
    Events events;
    CRITICAL_SECTION section;
    IMFAttributes *attributes = nullptr;
    IMFPresentationDescriptor *presentation = nullptr;
    Stream *stream = nullptr;
    bool started = false, selected = false, over = false;

    Source() { InitializeCriticalSection(&section); }
    ~Source() override {
        Shutdown();
        if (stream) static_cast<Counted *>(stream)->release();
        drop(attributes); drop(presentation);
        DeleteCriticalSection(&section);
    }
    HRESULT create(int camera, IMFAttributes *from) {
        TRY(MFCreateEventQueue(&events.queue));
        TRY(MFCreateAttributes(&attributes, 8));
        if (from) TRY(from->CopyAllItems(attributes));
        TRY(describe_source(attributes));
        stream = new Stream(camera);
        if (!stream) return E_OUTOFMEMORY;
        TRY(stream->create(this));
        return MFCreatePresentationDescriptor(1, &stream->descriptor, &presentation);
    }

    CALL(HRESULT) QueryInterface(REFIID riid, void **out) override {
        if (!out) return E_POINTER;
        ANSWER(IID_IUnknown, IMFMediaSourceEx)
        ANSWER(IID_IMFMediaEventGenerator, IMFMediaEventGenerator)
        ANSWER(IID_IMFMediaSource, IMFMediaSource)
        ANSWER(IID_IMFMediaSourceEx, IMFMediaSourceEx)
        ANSWER(IID_IMFGetService, IMFGetService)
        ANSWER(IID_AllocatorControl, AllocatorControl)
        ANSWER(IID_Ks, KsControl)
        *out = nullptr;
        return E_NOINTERFACE;
    }
    REFERENCES
    EVENTS

    CALL(HRESULT) GetCharacteristics(DWORD *out) override {
        if (!out) return E_POINTER;
        Lock lock(section);
        *out = MFMEDIASOURCE_IS_LIVE;
        return over ? MF_E_SHUTDOWN : S_OK;
    }
    CALL(HRESULT) CreatePresentationDescriptor(IMFPresentationDescriptor **out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock lock(section);
        return over ? MF_E_SHUTDOWN : presentation->Clone(out);
    }
    CALL(HRESULT) Start(IMFPresentationDescriptor *wanted, const GUID *format, const PROPVARIANT *position) override {
        if (!wanted || !position) return E_INVALIDARG;
        if (format && *format != GUID_NULL) return MF_E_UNSUPPORTED_TIME_FORMAT;
        Lock lock(section);
        if (over) return MF_E_SHUTDOWN;
        DWORD count = 0;
        TRY(wanted->GetStreamDescriptorCount(&count));
        if (count != 1) return E_INVALIDARG;
        BOOL chosen = FALSE;
        IMFStreamDescriptor *descriptor;
        TRY(wanted->GetStreamDescriptorByIndex(0, &chosen, &descriptor));
        descriptor->Release();
        if (chosen) {
            TRY(presentation->SelectStream(0));
            TRY(stream->begin());
            TRY(events.say(selected ? MEUpdatedStream : MENewStream, static_cast<Stream2 *>(stream)));
            TRY(stream->events.say_time(MEStreamStarted));
        } else if (selected) {
            TRY(presentation->DeselectStream(0));
            stream->halt();
        }
        selected = chosen;
        started = true;
        return events.say_time(MESourceStarted);
    }
    CALL(HRESULT) Stop() override {
        Lock lock(section);
        if (over) return MF_E_SHUTDOWN;
        if (!started) return MF_E_INVALID_STATE_TRANSITION;
        started = false;
        stream->halt();
        if (selected) stream->events.say_time(MEStreamStopped);
        selected = false;
        presentation->DeselectStream(0);
        return events.say_time(MESourceStopped);
    }
    CALL(HRESULT) Pause() override { return MF_E_INVALID_STATE_TRANSITION; }
    CALL(HRESULT) Shutdown() override {
        Lock lock(section);
        if (over) return MF_E_SHUTDOWN;
        over = true;
        if (stream) stream->shutdown();
        events.end();
        return S_OK;
    }

    CALL(HRESULT) GetSourceAttributes(IMFAttributes **out) override { return give(attributes, out); }
    CALL(HRESULT) GetStreamAttributes(DWORD id, IMFAttributes **out) override {
        return id ? MF_E_INVALIDSTREAMNUMBER : give(stream->attributes, out);
    }
    HRESULT give(IMFAttributes *what, IMFAttributes **out) {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock lock(section);
        if (over) return MF_E_SHUTDOWN;
        what->AddRef();
        *out = what;
        return S_OK;
    }
    CALL(HRESULT) SetD3DManager(IUnknown *) override { return S_OK; }  // pictures are in memory
    CALL(HRESULT) GetService(REFGUID, REFIID, void **out) override {
        if (out) *out = nullptr;
        return MF_E_UNSUPPORTED_SERVICE;
    }
    CALL(HRESULT) SetDefaultAllocator(DWORD id, IUnknown *allocator) override {
        return id ? MF_E_INVALIDSTREAMNUMBER : stream->set_allocator(allocator);
    }
    CALL(HRESULT) GetAllocatorUsage(DWORD id, DWORD *input, int *usage) override {
        if (id) return MF_E_INVALIDSTREAMNUMBER;
        if (!input || !usage) return E_POINTER;
        *input = 0;
        *usage = 0;  // it uses the one it is given
        return S_OK;
    }
    CALL(HRESULT) KsProperty(void *, ULONG, void *, ULONG, ULONG *) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
    CALL(HRESULT) KsMethod(void *, ULONG, void *, ULONG, ULONG *) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
    CALL(HRESULT) KsEvent(void *, ULONG, void *, ULONG, ULONG *) override { return HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND); }
};

// Windows asks for this one, writes what it knows about the camera into it, and then wants the source.
struct Activate final : Counted, IMFActivate {
    int camera;
    IMFAttributes *store = nullptr;
    Source *source = nullptr;
    CRITICAL_SECTION section;

    explicit Activate(int which) : camera(which) { InitializeCriticalSection(&section); }
    ~Activate() override {
        DetachObject();
        drop(store);
        DeleteCriticalSection(&section);
    }
    CALL(HRESULT) QueryInterface(REFIID riid, void **out) override {
        if (!out) return E_POINTER;
        ANSWER(IID_IUnknown, IMFActivate)
        ANSWER(IID_IMFAttributes, IMFAttributes)
        ANSWER(IID_IMFActivate, IMFActivate)
        *out = nullptr;
        return E_NOINTERFACE;
    }
    REFERENCES

    CALL(HRESULT) ActivateObject(REFIID riid, void **out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock lock(section);
        if (!source) {
            Source *made = new Source();
            if (!made) return E_OUTOFMEMORY;
            HRESULT hr = made->create(camera, store);
            if (FAILED(hr)) {
                made->release();
                return hr;
            }
            source = made;
        }
        return source->QueryInterface(riid, out);
    }
    CALL(HRESULT) ShutdownObject() override {
        Lock lock(section);
        if (source) source->Shutdown();
        return S_OK;
    }
    CALL(HRESULT) DetachObject() override {
        Lock lock(section);
        if (source) source->release();
        source = nullptr;
        return S_OK;
    }

    CALL(HRESULT) GetItem(REFGUID k, PROPVARIANT *v) override { return store->GetItem(k, v); }
    CALL(HRESULT) GetItemType(REFGUID k, MF_ATTRIBUTE_TYPE *t) override { return store->GetItemType(k, t); }
    CALL(HRESULT) CompareItem(REFGUID k, REFPROPVARIANT v, WINBOOL *r) override { return store->CompareItem(k, v, r); }
    CALL(HRESULT) Compare(IMFAttributes *o, MF_ATTRIBUTES_MATCH_TYPE t, WINBOOL *r) override { return store->Compare(o, t, r); }
    CALL(HRESULT) GetUINT32(REFGUID k, UINT32 *v) override { return store->GetUINT32(k, v); }
    CALL(HRESULT) GetUINT64(REFGUID k, UINT64 *v) override { return store->GetUINT64(k, v); }
    CALL(HRESULT) GetDouble(REFGUID k, double *v) override { return store->GetDouble(k, v); }
    CALL(HRESULT) GetGUID(REFGUID k, GUID *v) override { return store->GetGUID(k, v); }
    CALL(HRESULT) GetStringLength(REFGUID k, UINT32 *n) override { return store->GetStringLength(k, n); }
    CALL(HRESULT) GetString(REFGUID k, LPWSTR v, UINT32 s, UINT32 *n) override { return store->GetString(k, v, s, n); }
    CALL(HRESULT) GetAllocatedString(REFGUID k, LPWSTR *v, UINT32 *n) override { return store->GetAllocatedString(k, v, n); }
    CALL(HRESULT) GetBlobSize(REFGUID k, UINT32 *n) override { return store->GetBlobSize(k, n); }
    CALL(HRESULT) GetBlob(REFGUID k, UINT8 *v, UINT32 s, UINT32 *n) override { return store->GetBlob(k, v, s, n); }
    CALL(HRESULT) GetAllocatedBlob(REFGUID k, UINT8 **v, UINT32 *n) override { return store->GetAllocatedBlob(k, v, n); }
    CALL(HRESULT) GetUnknown(REFGUID k, REFIID r, LPVOID *v) override { return store->GetUnknown(k, r, v); }
    CALL(HRESULT) SetItem(REFGUID k, REFPROPVARIANT v) override { return store->SetItem(k, v); }
    CALL(HRESULT) DeleteItem(REFGUID k) override { return store->DeleteItem(k); }
    CALL(HRESULT) DeleteAllItems() override { return store->DeleteAllItems(); }
    CALL(HRESULT) SetUINT32(REFGUID k, UINT32 v) override { return store->SetUINT32(k, v); }
    CALL(HRESULT) SetUINT64(REFGUID k, UINT64 v) override { return store->SetUINT64(k, v); }
    CALL(HRESULT) SetDouble(REFGUID k, double v) override { return store->SetDouble(k, v); }
    CALL(HRESULT) SetGUID(REFGUID k, REFGUID v) override { return store->SetGUID(k, v); }
    CALL(HRESULT) SetString(REFGUID k, LPCWSTR v) override { return store->SetString(k, v); }
    CALL(HRESULT) SetBlob(REFGUID k, const UINT8 *v, UINT32 n) override { return store->SetBlob(k, v, n); }
    CALL(HRESULT) SetUnknown(REFGUID k, IUnknown *v) override { return store->SetUnknown(k, v); }
    CALL(HRESULT) LockStore() override { return store->LockStore(); }
    CALL(HRESULT) UnlockStore() override { return store->UnlockStore(); }
    CALL(HRESULT) GetCount(UINT32 *n) override { return store->GetCount(n); }
    CALL(HRESULT) GetItemByIndex(UINT32 i, GUID *k, PROPVARIANT *v) override { return store->GetItemByIndex(i, k, v); }
    CALL(HRESULT) CopyAllItems(IMFAttributes *to) override { return store->CopyAllItems(to); }
};

struct Factory final : Counted, IClassFactory {
    int camera;
    explicit Factory(int which) : camera(which) {}
    CALL(HRESULT) QueryInterface(REFIID riid, void **out) override {
        if (!out) return E_POINTER;
        ANSWER(IID_IUnknown, IClassFactory)
        ANSWER(IID_IClassFactory, IClassFactory)
        *out = nullptr;
        return E_NOINTERFACE;
    }
    REFERENCES
    CALL(HRESULT) CreateInstance(IUnknown *outer, REFIID riid, void **out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        Activate *made = new Activate(camera);
        if (!made) return E_OUTOFMEMORY;
        HRESULT hr = MFCreateAttributes(&made->store, 8);
        if (SUCCEEDED(hr)) hr = made->QueryInterface(riid, out);
        made->release();
        return hr;
    }
    CALL(HRESULT) LockServer(BOOL lock) override {
        lock ? InterlockedIncrement(&objects_) : InterlockedDecrement(&objects_);
        return S_OK;
    }
};

extern "C" __declspec(dllexport) HRESULT STDMETHODCALLTYPE DllGetClassObject(REFCLSID id, REFIID riid, void **out) {
    if (!out) return E_POINTER;
    *out = nullptr;
    for (int camera = 0; camera < 2; camera++) {
        if (id != CAMERAS[camera]) continue;
        Factory *factory = new Factory(camera);
        if (!factory) return E_OUTOFMEMORY;
        HRESULT hr = factory->QueryInterface(riid, out);
        factory->release();
        return hr;
    }
    return CLASS_E_CLASSNOTAVAILABLE;
}

extern "C" __declspec(dllexport) HRESULT STDMETHODCALLTYPE DllCanUnloadNow() { return objects_ ? S_FALSE : S_OK; }

extern "C" BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, void *) {
    if (reason == DLL_PROCESS_ATTACH) DisableThreadLibraryCalls(instance);
    return TRUE;
}
