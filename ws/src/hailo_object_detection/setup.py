from glob import glob
from setuptools import find_packages, setup

package_name = 'hailo_object_detection'

setup(
    name=package_name,
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        *[('share/' + package_name + '/' + directory, glob(directory + '/*.' + ext))
          for directory, ext in [('config', 'yaml'), ('config/labels', 'txt'),
                                 ('config/onnx', 'json'), ('launch', 'py')]],
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='picarx',
    maintainer_email='sotnik2804@gmail.com',
    description='Configurable Hailo-8 YOLO detector for PiCar-X',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'detector_node = hailo_object_detection.detector_node:main',
        ],
    },
)
