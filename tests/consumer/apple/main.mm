#import <UIKit/UIKit.h>
#include "drawing.hpp"

@interface DrawingApp : UIResponder <UIApplicationDelegate>
@property(nonatomic, strong) UIWindow* window;
@end

@implementation DrawingApp
- (BOOL)application:(UIApplication*)app didFinishLaunchingWithOptions:(NSDictionary*)options {
    std::array<std::uint32_t, image_size * image_size> pixels{};
    const int status = draw(pixels);
    if (status) {
        NSLog(@"Skia pixel check failed (%d)", status);
        return NO;
    }
    auto screen = [UIScreen mainScreen];
    self.window = [[UIWindow alloc] initWithFrame:screen.bounds];
    UIViewController* view = [UIViewController new];
    NSData* data = [NSData dataWithBytes:pixels.data() length:sizeof(pixels)];
    CGDataProviderRef provider = CGDataProviderCreateWithCFData((__bridge CFDataRef)data);
    CGColorSpaceRef space = CGColorSpaceCreateDeviceRGB();
    CGImageRef image = CGImageCreate(image_size, image_size, 8, 32, image_size * 4, space,
        kCGBitmapByteOrder32Little | kCGImageAlphaPremultipliedFirst, provider, nullptr, false,
        kCGRenderingIntentDefault);
    view.view.layer.contents = (__bridge id)image;
    view.view.layer.magnificationFilter = kCAFilterNearest;
    CGImageRelease(image);
    CGDataProviderRelease(provider);
    CGColorSpaceRelease(space);
    self.window.rootViewController = view;
    [self.window makeKeyAndVisible];
    return YES;
}
@end

int main(int argc, char* argv[]) {
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass([DrawingApp class]));
    }
}
