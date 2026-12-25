#include "include/core/SkCanvas.h"
#include "include/core/SkImage.h"
#include "include/core/SkPaint.h"
#include "include/core/SkRect.h"
#include "include/core/SkSurface.h"
#include "include/gpu/graphite/Context.h"
#include "include/gpu/graphite/ContextOptions.h"
#include "include/gpu/graphite/Recorder.h"
#include "include/gpu/graphite/Recording.h"
#include "include/gpu/graphite/Surface.h"
#include "include/gpu/graphite/vk/VulkanGraphiteContext.h"
#include "include/gpu/vk/VulkanBackendContext.h"
#include "include/gpu/vk/VulkanExtensions.h"

#include <vulkan/vulkan.h>

#include <array>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <vector>

namespace {

void require(bool condition, const char* message)
{
    if (!condition)
        throw std::runtime_error(message);
}

void check(VkResult result, const char* message)
{
    if (result != VK_SUCCESS)
        throw std::runtime_error(std::string(message) + " (" + std::to_string(result) + ")");
}

// 每个样例资源独占一块内存。CPU 可见资源只使用 coherent 类型，避免读回依赖显式失效区间。
class DedicatedMemory final : public skgpu::VulkanMemoryAllocator {
public:
    DedicatedMemory(VkPhysicalDevice physical, VkDevice device) : device_(device)
    {
        vkGetPhysicalDeviceMemoryProperties(physical, &properties_);
    }

    VkResult allocateImageMemory(VkImage image, uint32_t flags, skgpu::VulkanBackendMemory* handle) override
    {
        VkMemoryRequirements requirements{};
        vkGetImageMemoryRequirements(device_, image, &requirements);
        VkMemoryDedicatedAllocateInfo dedicated{};
        dedicated.sType = VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO;
        dedicated.image = image;
        return allocate(requirements, false, flags, dedicated, handle);
    }

    VkResult allocateBufferMemory(VkBuffer buffer, BufferUsage usage, uint32_t flags,
                                 skgpu::VulkanBackendMemory* handle) override
    {
        VkMemoryRequirements requirements{};
        vkGetBufferMemoryRequirements(device_, buffer, &requirements);
        VkMemoryDedicatedAllocateInfo dedicated{};
        dedicated.sType = VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO;
        dedicated.buffer = buffer;
        return allocate(requirements, usage != BufferUsage::kGpuOnly, flags, dedicated, handle);
    }

    void getAllocInfo(const skgpu::VulkanBackendMemory& handle, skgpu::VulkanAlloc* result) const override
    {
        *result = allocation(handle).info;
    }

    VkResult mapMemory(const skgpu::VulkanBackendMemory& handle, void** result) override
    {
        auto& item = allocation(handle);
        if (item.persistent) {
            *result = item.persistent;
            return VK_SUCCESS;
        }
        return vkMapMemory(device_, item.info.fMemory, 0, VK_WHOLE_SIZE, 0, result);
    }

    void unmapMemory(const skgpu::VulkanBackendMemory& handle) override
    {
        const auto& item = allocation(handle);
        if (!item.persistent)
            vkUnmapMemory(device_, item.info.fMemory);
    }

    void freeMemory(const skgpu::VulkanBackendMemory& handle) override
    {
        auto* item = &allocation(handle);
        if (item->persistent)
            vkUnmapMemory(device_, item->info.fMemory);
        vkFreeMemory(device_, item->info.fMemory, nullptr);
        allocated_ -= item->info.fSize;
        delete item;
    }

    std::pair<uint64_t, uint64_t> totalAllocatedAndUsedMemory() const override
    {
        return {allocated_, allocated_};
    }

private:
    struct Allocation {
        skgpu::VulkanAlloc info;
        void* persistent = nullptr;
    };

    static Allocation& allocation(skgpu::VulkanBackendMemory handle)
    {
        return *reinterpret_cast<Allocation*>(handle);
    }

    VkResult allocate(const VkMemoryRequirements& requirements, bool host, uint32_t flags,
                      const VkMemoryDedicatedAllocateInfo& dedicated, skgpu::VulkanBackendMemory* handle)
    {
        if (flags & kProtected_AllocationPropertyFlag)
            return VK_ERROR_FEATURE_NOT_PRESENT;
        const VkMemoryPropertyFlags wanted = host
            ? VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT
            : VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT;
        uint32_t index = 0;
        for (; index < properties_.memoryTypeCount; ++index) {
            const auto properties = properties_.memoryTypes[index].propertyFlags;
            if ((requirements.memoryTypeBits & (1u << index)) && (properties & wanted) == wanted)
                break;
        }
        if (index == properties_.memoryTypeCount)
            return VK_ERROR_FEATURE_NOT_PRESENT;

        auto item = std::make_unique<Allocation>();
        VkMemoryAllocateInfo info{};
        info.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        info.pNext = &dedicated;
        info.allocationSize = requirements.size;
        info.memoryTypeIndex = index;
        VkResult result = vkAllocateMemory(device_, &info, nullptr, &item->info.fMemory);
        if (result != VK_SUCCESS)
            return result;
        item->info.fSize = requirements.size;
        item->info.fFlags = host ? skgpu::VulkanAlloc::kMappable_Flag : 0;
        if (host && (flags & kPersistentlyMapped_AllocationPropertyFlag)) {
            result = vkMapMemory(device_, item->info.fMemory, 0, VK_WHOLE_SIZE, 0, &item->persistent);
            if (result != VK_SUCCESS) {
                vkFreeMemory(device_, item->info.fMemory, nullptr);
                return result;
            }
        }
        allocated_ += requirements.size;
        *handle = reinterpret_cast<skgpu::VulkanBackendMemory>(item.release());
        allocation(*handle).info.fBackendMemory = *handle;
        return VK_SUCCESS;
    }

    VkDevice device_;
    VkPhysicalDeviceMemoryProperties properties_{};
    uint64_t allocated_ = 0;
};

struct Device {
    VkInstance instance = VK_NULL_HANDLE;
    VkDevice logical = VK_NULL_HANDLE;

    ~Device()
    {
        if (logical) {
            vkDeviceWaitIdle(logical);
            vkDestroyDevice(logical, nullptr);
        }
        if (instance)
            vkDestroyInstance(instance, nullptr);
    }
};

struct Pixels {
    uint32_t background = 0;
    uint32_t interior = 0;
    bool ready = false;
};

void read_pixels(void* state, std::unique_ptr<const SkImage::AsyncReadResult> result)
{
    if (!result || result->count() != 1 || result->rowBytes(0) < 4 * sizeof(uint32_t))
        return;
    const auto* data = static_cast<const char*>(result->data(0));
    auto& pixels = *static_cast<Pixels*>(state);
    std::memcpy(&pixels.background, data, sizeof(pixels.background));
    std::memcpy(&pixels.interior, data + result->rowBytes(0) + sizeof(uint32_t), sizeof(pixels.interior));
    pixels.ready = true;
}

}  // namespace

int main(int argc, char** argv)
try {
    require(argc == 2, "usage: vulkan /dev/dri/renderD128");
    struct stat expected{};
    require(stat(argv[1], &expected) == 0 && S_ISCHR(expected.st_mode), "render node is not a character device");

    Device device;
    VkApplicationInfo app{};
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.apiVersion = VK_API_VERSION_1_1;
    VkInstanceCreateInfo create{};
    create.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    create.pApplicationInfo = &app;
    check(vkCreateInstance(&create, nullptr, &device.instance), "create Vulkan instance");

    uint32_t count = 0;
    check(vkEnumeratePhysicalDevices(device.instance, &count, nullptr), "count Vulkan devices");
    std::vector<VkPhysicalDevice> devices(count);
    check(vkEnumeratePhysicalDevices(device.instance, &count, devices.data()), "enumerate Vulkan devices");

    VkPhysicalDevice physical = VK_NULL_HANDLE;
    VkPhysicalDeviceProperties selected{};
    bool enable_driver_properties = false;
    for (auto candidate : devices) {
        uint32_t extension_count = 0;
        check(vkEnumerateDeviceExtensionProperties(candidate, nullptr, &extension_count, nullptr),
              "count device extensions");
        std::vector<VkExtensionProperties> extensions(extension_count);
        check(vkEnumerateDeviceExtensionProperties(candidate, nullptr, &extension_count, extensions.data()),
              "enumerate device extensions");
        bool supports_drm = false;
        bool supports_driver_properties = false;
        for (const auto& property : extensions) {
            if (std::strcmp(property.extensionName, VK_EXT_PHYSICAL_DEVICE_DRM_EXTENSION_NAME) == 0)
                supports_drm = true;
            if (std::strcmp(property.extensionName, VK_KHR_DRIVER_PROPERTIES_EXTENSION_NAME) == 0)
                supports_driver_properties = true;
        }
        if (!supports_drm)
            continue;

        // 同一型号的 GPU 也可能对应不同节点，必须比较渲染节点设备号。
        VkPhysicalDeviceDrmPropertiesEXT drm{};
        drm.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRM_PROPERTIES_EXT;
        VkPhysicalDeviceProperties2 properties{};
        properties.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2;
        properties.pNext = &drm;
        vkGetPhysicalDeviceProperties2(candidate, &properties);
        const auto type = properties.properties.deviceType;
        const bool hardware = type == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ||
                              type == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU;
        if (hardware && drm.hasRender && drm.renderMajor == major(expected.st_rdev)
            && drm.renderMinor == minor(expected.st_rdev)) {
            require(!physical, "multiple Vulkan devices match the requested node");
            physical = candidate;
            selected = properties.properties;
            enable_driver_properties = supports_driver_properties;
        }
    }
    require(physical && selected.apiVersion >= VK_API_VERSION_1_1, "no matching hardware Vulkan 1.1 device");

    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, nullptr);
    std::vector<VkQueueFamilyProperties> families(count);
    vkGetPhysicalDeviceQueueFamilyProperties(physical, &count, families.data());
    uint32_t index = 0;
    while (index < count && !(families[index].queueFlags & VK_QUEUE_GRAPHICS_BIT))
        ++index;
    require(index < count, "no graphics queue");
    const float priority = 1;
    VkDeviceQueueCreateInfo queue_info{};
    queue_info.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
    queue_info.queueFamilyIndex = index;
    queue_info.queueCount = 1;
    queue_info.pQueuePriorities = &priority;
    VkDeviceCreateInfo device_info{};
    device_info.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
    device_info.queueCreateInfoCount = 1;
    device_info.pQueueCreateInfos = &queue_info;
    const char* driver_properties = VK_KHR_DRIVER_PROPERTIES_EXTENSION_NAME;
    if (enable_driver_properties) {
        device_info.enabledExtensionCount = 1;
        device_info.ppEnabledExtensionNames = &driver_properties;
    }
    check(vkCreateDevice(physical, &device_info, nullptr, &device.logical), "create Vulkan device");

    skgpu::VulkanBackendContext backend{};
    backend.fInstance = device.instance;
    backend.fPhysicalDevice = physical;
    backend.fDevice = device.logical;
    backend.fGraphicsQueueIndex = index;
    backend.fMaxAPIVersion = app.apiVersion;
    vkGetDeviceQueue(device.logical, index, 0, &backend.fQueue);
    backend.fGetProc = [](const char* name, VkInstance instance, VkDevice logical) {
        return logical ? vkGetDeviceProcAddr(logical, name) : vkGetInstanceProcAddr(instance, name);
    };
    skgpu::VulkanExtensions enabled;
    enabled.init(backend.fGetProc, device.instance, physical, 0, nullptr,
                 device_info.enabledExtensionCount, device_info.ppEnabledExtensionNames);
    backend.fVkExtensions = &enabled;
    backend.fMemoryAllocator = sk_make_sp<DedicatedMemory>(physical, device.logical);

    Pixels pixels;
    auto context = skgpu::graphite::ContextFactory::MakeVulkan(backend, {});
    require(context != nullptr, "could not create Graphite Vulkan context");
    auto recorder = context->makeRecorder();
    require(recorder != nullptr, "could not create Graphite recorder");
    const auto image = SkImageInfo::MakeN32Premul(4, 4);
    auto surface = SkSurfaces::RenderTarget(recorder.get(), image);
    require(surface != nullptr, "could not create Graphite render target");
    auto* canvas = surface->getCanvas();
    canvas->clear(SK_ColorBLUE);
    SkPaint paint;
    paint.setColor(SK_ColorGREEN);
    canvas->drawRect(SkRect::MakeXYWH(1, 1, 2, 2), paint);
    auto recording = recorder->snap();
    require(recording != nullptr, "could not snap Graphite recording");
    skgpu::graphite::InsertRecordingInfo insert{};
    insert.fRecording = recording.get();
    require(context->insertRecording(insert) == skgpu::graphite::InsertStatus::kSuccess, "recording insertion failed");
    context->asyncRescaleAndReadPixels(surface.get(), image, SkIRect::MakeWH(4, 4),
                                      SkImage::RescaleGamma::kSrc, SkImage::RescaleMode::kNearest,
                                      read_pixels, &pixels);
    require(context->submit(skgpu::graphite::SyncToCpu::kYes), "Graphite submission failed");
    require(pixels.ready && pixels.background == SK_ColorBLUE && pixels.interior == SK_ColorGREEN,
            "incorrect Graphite Vulkan readback");

    std::cout << "{\"actual_backend\":\"Vulkan\",\"device\":" << std::quoted(selected.deviceName)
              << ",\"vendor_id\":" << selected.vendorID << ",\"device_id\":" << selected.deviceID
              << ",\"render_major\":" << major(expected.st_rdev) << ",\"render_minor\":" << minor(expected.st_rdev)
              << ",\"submitted\":true,\"readback\":true,\"executed\":1,\"background\":"
              << pixels.background << ",\"interior\":" << pixels.interior << "}\n";
}
catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
